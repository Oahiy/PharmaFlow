from contextlib import aclosing

import pytest
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore
from langgraph.types import Command
from test_multi_graph import config_for, payload, request, task, turn

from agent.approvals import ApprovalInterrupt
from agent.config import GraphSettings
from agent.graph import build_graph
from agent.templates import ScreeningTemplate
from mcp_servers.chem.models import (
    EnumerateAnalogsInput,
    LipinskiThresholds,
    MoleculeInput,
)
from mcp_servers.chem.tools import compute_properties, enumerate_analogs


class RecordingStore(InMemoryStore):
    def __init__(self):
        super().__init__()
        self.writes = []

    async def aput(self, namespace, key, value, **kwargs):
        self.writes.append((namespace, key, value))
        await super().aput(namespace, key, value, **kwargs)


def build(model, tools, store):
    return build_graph(
        model,
        tools,
        InMemorySaver(),
        settings=GraphSettings(mode="multi"),
        extraction_model=model,
        store=store,
    )


async def test_review_rejects_invalid_resumes_then_reruns_only_the_approval_node(
    task8_model,
    analog_replies,
    analog_tools,
    mcp_tool,
):
    @mcp_tool("lit")
    def search_trials():
        """Return the evidence for the parallel branch."""
        return "已查阅登记。"

    tools, calls = analog_tools
    original = enumerate_analogs(EnumerateAnalogsInput(smiles="Cc1ccccc1"))
    first, second, third, *_ = original.analogs
    rationale = f"检查 `{third.smiles}C` 和 `CCCCO`。先考虑 `{second.smiles}`，再考虑 `{first.smiles}`。"
    replies = analog_replies(task("lit", "search_trials"), rationale=rationale)
    replies["LitResearcher"] = [
        request(("search_trials", "lit", {})),
        AIMessage(content="已核对登记。"),
    ]
    model = task8_model(replies=replies)
    store = RecordingStore()
    graph = build(model, [*tools, search_trials], store)
    config = config_for(graph, 2)
    namespace = (config["configurable"]["user_id"], "templates")

    await graph.ainvoke(
        turn("核对 KRAS G12C 证据并降低 Cc1ccccc1 的 LogP。", 2), config
    )
    paused = await graph.aget_state(config, subgraphs=True)
    (pending,) = paused.interrupts
    proposal = ApprovalInterrupt.model_validate(pending.value)
    (pending_worker,) = (node for node in paused.tasks if node.interrupts)
    assert pending_worker.state.next == ("approve_analogs",)
    assert proposal.parent == original.parent
    assert proposal.rationale == rationale
    assert [row.smiles for row in proposal.analogs if row.recommended] == [
        second.smiles,
        first.smiles,
    ]
    assert [row.smiles for row in proposal.analogs] == [
        second.smiles,
        first.smiles,
        *(row.smiles for row in original.analogs[2:]),
    ]
    assert proposal.suggested_template.target == "KRAS G12C"
    assert paused.values["critique_passes"] == 0
    assert paused.values["evidence_results"][0].conclusion == "已核对登记。"

    for invalid, error in (
        ({"approved_smiles": ["CCO\nC1"]}, "非法 SMILES"),
        ({"approved_smiles": ["CCO"], "save_template": True}, "必须提供 template"),
    ):
        await graph.ainvoke(Command(resume=invalid), config)
        paused = await graph.aget_state(config)
        (rejected,) = paused.interrupts
        assert rejected.id != pending.id
        assert error in rejected.value["validation_error"]
        assert paused.values["critique_passes"] == 0
        assert list(calls) == ["enumerate_analogs"]
        assert store.writes == []
        assert await store.asearch(namespace) == []
        pending = rejected

    template = ScreeningTemplate(
        target=" kras_g12c ",
        thresholds=LipinskiThresholds(max_mw=50),
        search_terms=["KRAS G12C toxicity"],
    )
    decision = {
        "approved_smiles": [second.smiles, "CCO"],
        "save_template": True,
        "template": template.model_dump(mode="json"),
    }
    stream = graph.astream(
        Command(resume=decision), config, stream_mode="updates", subgraphs=True
    )
    async with aclosing(stream):
        nodes = [
            (namespace, key)
            async for namespace, update in stream
            if "__metadata__" not in update  # Exclude the cached LitResearcher result.
            for key in update
        ]
    completed = await graph.aget_state(config)
    assert completed.interrupts == completed.next == ()
    assert completed.values["critique_passes"] == 1
    assert [node for namespace, node in nodes if not namespace] == [
        "MolAnalyst",
        "Critic",
        "Reporter",
    ]
    assert [node for namespace, node in nodes if namespace] == [
        "approve_analogs",
        "recompute_approved",
        "finalize",
    ]
    (result,) = completed.values["molecule_results"]
    assert result.confirmed_template == template
    comparison = result.analog_comparison
    assert comparison.thresholds == template.thresholds
    original_row, edited = comparison.approved
    assert (original_row.smiles, original_row.edited, original_row.passes_lipinski) == (
        second.smiles,
        False,
        False,
    )
    assert (edited.smiles, edited.edited, edited.passes_lipinski) == ("CCO", True, True)
    (expected,) = compute_properties(MoleculeInput(smiles=["CCO"])).results
    assert edited.delta_logp == pytest.approx(expected.logp - comparison.parent.logp)
    assert edited.qed == pytest.approx(expected.qed)
    assert {name: len(requests) for name, requests in calls.items()} == {
        "enumerate_analogs": 1,
        "compute_properties": 1,
        "filter_druglike": 1,
    }
    assert calls["compute_properties"][0].smiles == [second.smiles, "CCO"]
    assert calls["filter_druglike"][0].thresholds == template.thresholds
    assert {role: len(model.received[role]) for role in replies} == {
        "Planner": 1,
        "MolAnalyst": 2,
        "LitResearcher": 2,
        "Reporter": 1,
    }
    assert store.writes == [(namespace, "KRAS G12C", template.model_dump(mode="json"))]
    assert (await store.aget(namespace, "KRAS G12C")).value == template.model_dump(
        mode="json"
    )
    assert "人工编辑后批准 | `CCO`" in completed.values["messages"][-1].text


@pytest.mark.parametrize("no_candidates", [False, True])
async def test_ordinary_molecule_tasks_skip_approval_and_recomputation(
    task8_model,
    plan_reply,
    analog_replies,
    analog_tools,
    no_candidates,
):
    tools, calls = analog_tools
    replies = (
        analog_replies(parent="O", rationale="此次枚举没有候选。")
        if no_candidates
        else {
            "Planner": [plan_reply(task("mol", "compute_properties"))],
            "MolAnalyst": [
                request(
                    (
                        "compute_properties",
                        "properties",
                        {"request": {"smiles": ["CCO"]}},
                    )
                ),
                AIMessage(content="已取得性质。"),
            ],
            "Reporter": [AIMessage(content="筛选完成。")],
        }
    )
    store = RecordingStore()
    graph = build(task8_model(replies=replies), tools, store)
    config = config_for(graph)
    stream = graph.astream(
        turn("评估候选。"), config, stream_mode="updates", subgraphs=True
    )
    async with aclosing(stream):
        worker_nodes = [
            node async for namespace, update in stream for node in update if namespace
        ]
    assert worker_nodes == ["react", "tools", "react", "finalize"]
    assert list(calls) == [
        "enumerate_analogs" if no_candidates else "compute_properties"
    ]
    assert store.writes == []
    state = await graph.aget_state(config)
    assert state.interrupts == ()
    assert state.values["molecule_results"][0].analog_comparison is None


async def test_resume_without_saving_uses_recalled_thresholds(
    task8_model, analog_replies, analog_tools
):
    tools, calls = analog_tools
    store = RecordingStore()
    model = task8_model(replies=analog_replies())
    graph = build(model, tools, store)
    config = config_for(graph)
    namespace = (config["configurable"]["user_id"], "templates")
    template = ScreeningTemplate(
        target="KRAS G12C",
        thresholds=LipinskiThresholds(max_mw=40),
        search_terms=["lung cancer"],
    )
    await store.aput(namespace, template.target, template.model_dump(mode="json"))
    store.writes.clear()
    await graph.ainvoke(turn("降低kras--g12c母核 Cc1ccccc1 的 LogP。"), config)
    pending = (await graph.aget_state(config)).interrupts[0]
    assert pending.value["suggested_template"] == template.model_dump(mode="json")
    result = await graph.ainvoke(Command(resume={"approved_smiles": ["CCO"]}), config)
    assert calls["filter_druglike"][0].thresholds == template.thresholds
    assert (
        result["molecule_results"][0].analog_comparison.approved[0].passes_lipinski
        is False
    )
    assert result["molecule_results"][0].confirmed_template is None
    assert store.writes == []


async def test_single_agent_recalls_a_template_from_the_query_and_dialogue(
    task8_model, analog_tools
):
    tools, _ = analog_tools
    store = InMemoryStore()
    model = task8_model(
        replies={"single": [AIMessage(content="完成。") for _ in range(3)]}
    )
    graph = build_graph(model, tools, InMemorySaver(), store=store)
    config = config_for(graph)
    user = config["configurable"]["user_id"]
    template = ScreeningTemplate(
        target="kras-g12c",
        thresholds=LipinskiThresholds(max_mw=600),
        search_terms=["KRAS inhibitor"],
    )
    await store.aput(
        (user, "templates"), template.target, template.model_dump(mode="json")
    )
    for question in ("按上次条件分析KRAS_G12C。", "能再筛一次吗？"):
        result = await graph.ainvoke(turn(question), config)
        assert result["recalled_template"] == template
        messages, names = model.received["single"][-1]
        assert payload(messages[0], "recalled_template") == template.model_dump(
            mode="json"
        )
        assert "enumerate_analogs" not in names

    anonymous = config_for(graph)
    del anonymous["configurable"]["user_id"]
    result = await graph.ainvoke(turn("按上次条件分析 KRAS G12C。"), anonymous)
    assert result["recalled_template"] is None
    assert (
        '<data kind="recalled_template">' not in model.received["single"][-1][0][0].text
    )
