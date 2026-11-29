import json
from uuid import uuid4

from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.serde import _msgpack
from langgraph.types import Command

from agent.approvals import AnalogComparison, ApprovalDecision, ApprovalInterrupt
from agent.config import GraphSettings
from agent.graph import build_graph, resume_config
from agent.persistence import open_connection_pool, setup_checkpointer, setup_store
from agent.templates import ScreeningTemplate
from mcp_servers.chem.models import LipinskiThresholds


async def build(pool, model, tools):
    store = await setup_store(pool)
    graph = build_graph(
        model,
        tools,
        await setup_checkpointer(pool),
        settings=GraphSettings(mode="multi"),
        extraction_model=model,
        store=store,
    )
    return graph, store


def turn(question):
    return {
        "messages": [HumanMessage(content=question)],
        "step_count": 0,
        "max_steps": 2,
    }


def new_config(user_id=None):
    return {
        "configurable": {
            "thread_id": str(uuid4()),
            "user_id": str(uuid4()) if user_id is None else user_id,
        }
    }


def decision_for(template):
    return {
        "approved_smiles": ["CCO"],
        "save_template": True,
        "template": template.model_dump(mode="json"),
    }


def recalled_from(system):
    _, marker, block = system.text.partition('<data kind="recalled_template">')
    return json.loads(block.split("</data>", 1)[0]) if marker else None


async def test_template_is_recalled_and_applied_in_a_new_thread_only_for_its_user(
    database_url,
    run_config,
    task8_model,
    plan_reply,
    analog_replies,
    analog_tools,
    mcp_tool,
):
    searches = []

    @mcp_tool("lit")
    def search_evidence(request: dict[str, str]):
        """Return a fixed local literature result and record the query."""
        searches.append(request["query"])
        return "已检查本地证据。"

    class TemplateDrivenModel(task8_model):
        def _reply(self, messages, tools):
            reply = super()._reply(messages, tools)
            recalled = recalled_from(messages[0])
            if recalled is not None:
                for call in reply.tool_calls:
                    if call["name"] == "filter_druglike":
                        call["args"]["request"]["thresholds"] = recalled["thresholds"]
                    if call["name"] == "search_evidence":
                        call["args"]["request"]["query"] = " AND ".join(
                            recalled["search_terms"]
                        )
            return reply

    def tool_reply(name, request):
        return AIMessage(
            content="",
            tool_calls=[{"name": name, "id": name, "args": {"request": request}}],
        )

    tools, calls = analog_tools
    user_id = run_config["configurable"]["user_id"]
    namespace = (user_id, "templates")
    template = ScreeningTemplate(
        target=" kras-g12c ",
        thresholds=LipinskiThresholds(max_mw=40),
        search_terms=["KRAS inhibitor", "NSCLC"],
    )
    first_model = task8_model(replies=analog_replies())

    async with open_connection_pool(database_url) as pool:
        graph, store = await build(pool, first_model, tools)
        await graph.ainvoke(turn("为 KRAS G12C 母核降低 LogP。"), run_config)
        paused = await graph.aget_state(run_config)
        assert paused.interrupts
        assert await store.aget(namespace, template.target) is None
        await graph.ainvoke(
            Command(resume=decision_for(template)),
            await resume_config(graph, run_config, paused),
        )
        assert (
            await store.aget(namespace, template.target)
        ).value == template.model_dump(mode="json")

    followup_plan = plan_reply(
        {"id": "mol", "kind": "mol", "goal": "筛选", "tools": ["filter_druglike"]},
        {"id": "lit", "kind": "lit", "goal": "检索", "tools": ["search_evidence"]},
    )
    model = TemplateDrivenModel(
        replies={
            "Planner": [followup_plan] * 2,
            "MolAnalyst": [
                tool_reply("filter_druglike", {"smiles": ["CCO"]}),
                AIMessage(content="已筛选。"),
            ]
            * 2,
            "LitResearcher": [
                tool_reply("search_evidence", {"query": "KRAS G12C"}),
                AIMessage(content="已检索。"),
            ]
            * 2,
            "Reporter": [AIMessage(content="报告完成。")] * 2,
        }
    )
    async with open_connection_pool(database_url) as pool:
        graph, store = await build(pool, model, [*tools, search_evidence])
        followup = new_config(user_id)
        other_user = new_config()
        question = turn("按上次条件分析KRAS_G12C候选分子并查证据。")
        recalled = await graph.ainvoke(question, followup)
        isolated = await graph.ainvoke(question, other_user)

        assert type(recalled["recalled_template"]) is ScreeningTemplate
        assert recalled["recalled_template"] == template
        assert isolated["recalled_template"] is None
        for role in ("Planner", "MolAnalyst", "LitResearcher"):
            assert recalled_from(model.received[role][0][0][0]) == template.model_dump(
                mode="json"
            )
            assert recalled_from(model.received[role][-1][0][0]) is None
        assert [request.thresholds for request in calls["filter_druglike"]] == [
            template.thresholds,
            template.thresholds,
            LipinskiThresholds(),
        ]
        assert searches == ["KRAS inhibitor AND NSCLC", "KRAS G12C"]
        assert (
            await store.asearch((other_user["configurable"]["user_id"], "templates"))
            == []
        )


async def test_approval_resumes_on_an_independent_postgres_pool_with_strict_serialization(
    database_url,
    run_config,
    task8_model,
    analog_replies,
    analog_tools,
):
    assert _msgpack.STRICT_MSGPACK_ENABLED
    tools, calls = analog_tools
    replies = analog_replies()
    original_model = task8_model(
        replies={kind: values for kind, values in replies.items() if kind != "Reporter"}
    )
    template = ScreeningTemplate(
        target="KRAS G12C",
        thresholds=LipinskiThresholds(max_mw=625),
        search_terms=["KRAS G12C"],
    )
    decision = decision_for(template)
    question = "给出改造候选并重算性质。"
    namespace = (run_config["configurable"]["user_id"], "templates")

    async with open_connection_pool(database_url) as pool_a:
        graph, store = await build(pool_a, original_model, tools)
        await graph.ainvoke(turn(question), run_config)
        paused = await graph.aget_state(run_config)
        (first_interrupt,) = paused.interrupts
        assert await store.asearch(namespace) == []

    resumed_model = task8_model(replies={"Reporter": replies["Reporter"]})
    async with open_connection_pool(database_url) as pool_b:
        assert pool_a is not pool_b
        resumed_graph, store = await build(pool_b, resumed_model, tools)
        restored = await resumed_graph.aget_state(run_config, subgraphs=True)
        assert restored.interrupts == (first_interrupt,)
        (worker,) = (task for task in restored.tasks if task.interrupts)
        assert worker.state.next == ("approve_analogs",)
        assert type(worker.state.values["approval_proposal"]) is ApprovalInterrupt
        resumed = await resumed_graph.ainvoke(
            Command(
                resume={first_interrupt.id: ApprovalDecision.model_validate(decision)}
            ),
            await resume_config(resumed_graph, run_config, restored),
        )
        completed = await resumed_graph.aget_state(run_config)
        assert completed.next == completed.interrupts == ()
        assert completed.values["critique_passes"] == 1
        assert set(resumed_model.received) == {"Reporter"}
        assert {
            role: len(calls) for role, calls in original_model.received.items()
        } == {"Planner": 1, "MolAnalyst": 2}
        cross_instance_calls = {
            name: requests.copy() for name, requests in calls.items()
        }
        assert {
            name: len(requests) for name, requests in cross_instance_calls.items()
        } == {"enumerate_analogs": 1, "compute_properties": 1, "filter_druglike": 1}
        (cross_instance_saved,) = await store.asearch(namespace)

        calls.clear()
        baseline_model = task8_model(replies=replies)
        baseline_graph, store = await build(pool_b, baseline_model, tools)
        baseline_config = new_config()
        await baseline_graph.ainvoke(turn(question), baseline_config)
        baseline_pause = await baseline_graph.aget_state(baseline_config)
        baseline = await baseline_graph.ainvoke(
            Command(resume=decision),
            await resume_config(baseline_graph, baseline_config, baseline_pause),
        )
        (baseline_saved,) = await store.asearch(
            (baseline_config["configurable"]["user_id"], "templates")
        )

    (cross_result,) = completed.values["molecule_results"]
    (baseline_result,) = baseline["molecule_results"]
    assert type(cross_result.analog_comparison) is AnalogComparison
    assert cross_result.analog_comparison == baseline_result.analog_comparison
    assert (
        cross_result.confirmed_template
        == baseline_result.confirmed_template
        == template
    )
    assert calls == cross_instance_calls
    assert cross_instance_saved.key == baseline_saved.key == template.target
    assert (
        cross_instance_saved.value
        == baseline_saved.value
        == template.model_dump(mode="json")
    )
    assert resumed["messages"][-1].text == baseline["messages"][-1].text
