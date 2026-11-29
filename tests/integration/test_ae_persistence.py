from contextlib import aclosing

from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.serde import _msgpack

from agent.config import GraphSettings
from agent.evidence.models import (
    AEComparison,
    AEEvidence,
    AEQuery,
    AERetrievalRequest,
    EvidenceBatch,
)
from agent.graph import build_graph, resume_config, turn_recursion_limit
from agent.multi import REVIEW_AE
from agent.persistence import open_connection_pool, setup_checkpointer
from agent.state import WorkerResult


def tool_call(name, identifier, **request):
    return {"name": name, "id": identifier, "args": {"request": request}}


async def test_ae_supplement_and_typed_evidence_survive_new_postgres_pools(
    database_url,
    run_config,
    task8_model,
    plan_reply,
    extraction_reply,
    ae_tools,
    annotated_pubmed_record,
):
    assert _msgpack.STRICT_MSGPACK_ENABLED
    query = {
        "drugs": ["sotorasib", "adagrasib"],
        "terms": [],
        "indication": "NSCLC",
        "phase": "PHASE3",
        "severity": "grade_3_or_higher",
        "attribution": "treatment_related",
    }
    plan = plan_reply(
        {
            "id": "research",
            "kind": "lit",
            "goal": "核实两药三期安全性结果",
            "tools": ["get_trial_adverse_events", "search_evidence"],
        },
        ae_query=query,
    )
    steps = 4

    async def build(pool, model):
        return build_graph(
            model,
            ae_tools,
            await setup_checkpointer(pool),
            settings=GraphSettings(mode="multi"),
            extraction_model=model,
        )

    async with open_connection_pool(database_url) as pool:
        graph = await build(pool, task8_model(replies={"Planner": [plan]}))
        stream = graph.astream(
            {
                "messages": [
                    HumanMessage(
                        content="核查两药在 NSCLC 三期试验中的 ≥3 级治疗相关不良事件。"
                    )
                ],
                "max_steps": steps,
                "step_count": 0,
            },
            {**run_config, "recursion_limit": turn_recursion_limit(graph, steps)},
            stream_mode="updates",
            durability="sync",
        )
        async with aclosing(stream):
            assert "Planner" in await anext(stream)

    model = task8_model(
        replies={
            "LitResearcher": [
                AIMessage(
                    content="",
                    tool_calls=[
                        tool_call(
                            "get_trial_adverse_events", "trial", nct_id="NCT04685135"
                        ),
                        tool_call("search_evidence", "sotorasib", query="36764316"),
                    ],
                ),
                AIMessage(content="见 NCT04685135 和 PMID:36764316。"),
                AIMessage(
                    content="",
                    tool_calls=[
                        tool_call("search_evidence", "adagrasib", query="40783289"),
                    ],
                ),
                AIMessage(content="补充 PMID:40783289。"),
            ],
            "AEExtractor": [
                extraction_reply(annotated_pubmed_record("36764316")[1]),
                extraction_reply(annotated_pubmed_record("40783289")[1]),
            ],
            "Reporter": [AIMessage(content="报告正文。")],
        }
    )
    async with open_connection_pool(database_url) as pool:
        graph = await build(pool, model)
        pending = await graph.aget_state(run_config)
        assert pending.next == ("LitResearcher",)
        assert type(pending.values["ae_query"]) is AEQuery
        result = await graph.ainvoke(
            None, await resume_config(graph, run_config, pending)
        )
        assert result["critique_passes"] == 2
        assert result["ae_comparison"].gaps == []

    async with open_connection_pool(database_url) as pool:
        graph = await build(pool, task8_model(replies={}))
        restored = await graph.aget_state(run_config)
        requests = [
            issue.request
            async for snapshot in graph.aget_state_history(run_config)
            for issue in snapshot.values.get("issues", [])
            if issue.kind == "missing_evidence"
        ]
    assert restored.next == ()
    assert type(restored.values["ae_comparison"]) is AEComparison
    assert restored.values["ae_comparison"] == result["ae_comparison"]
    assert restored.values["ae_requested"] == ["gap:adagrasib:*"]
    assert requests and all(type(request) is AERetrievalRequest for request in requests)
    assert all(request.key == "gap:adagrasib:*" for request in requests)
    assert [worker.subtask_id for worker in restored.values["evidence_results"]] == [
        "research",
        "ae-supplement",
    ]
    for worker in restored.values["evidence_results"]:
        assert type(worker) is WorkerResult
        assert type(worker.extraction) is EvidenceBatch
        assert worker.extraction.records
        assert all(type(record) is AEEvidence for record in worker.extraction.records)
    assert restored.values["evidence_results"] == result["evidence_results"]
    assert restored.values["messages"] == result["messages"]


async def test_pubmed_join_uses_earlier_worker_artifacts_after_postgres_resume(
    database_url,
    run_config,
    task8_model,
    plan_reply,
    extraction_reply,
    pubmed_excerpt_tool,
    annotated_pubmed_record,
):
    expected, raw = annotated_pubmed_record("36764316")

    async def build(pool, model):
        return build_graph(
            model,
            [pubmed_excerpt_tool],
            await setup_checkpointer(pool),
            settings=GraphSettings(mode="multi"),
            extraction_model=model,
        )

    def search(index):
        return AIMessage(
            content="",
            tool_calls=[
                tool_call(
                    "search_evidence",
                    f"chunk-{index}",
                    query=f"pubmed:36764316:{index}",
                )
            ],
        )

    conclusion = AIMessage(content="查到 PMID:36764316。")
    planner = plan_reply(
        {
            "id": "lit",
            "kind": "lit",
            "goal": "查安全性结果",
            "tools": ["search_evidence"],
        },
        ae_query={"drugs": ["sotorasib"], "terms": []},
    )
    first = task8_model(
        replies={
            "Planner": [planner],
            "LitResearcher": [search(2), conclusion],
            "AEExtractor": [extraction_reply()],
        }
    )
    async with open_connection_pool(database_url) as pool:
        graph = await build(pool, first)
        steps = 4
        stream = graph.astream(
            {
                "messages": [HumanMessage(content="核查 sotorasib 的不良事件发生率")],
                "max_steps": steps,
                "step_count": 0,
            },
            {**run_config, "recursion_limit": turn_recursion_limit(graph, steps)},
            stream_mode="updates",
            durability="sync",
        )
        async with aclosing(stream):
            async for update in stream:
                if REVIEW_AE in update:
                    assert update[REVIEW_AE]["ae_comparison"].gaps
                    break

    resumed = task8_model(
        replies={
            "LitResearcher": [search(1), conclusion],
            "AEExtractor": [extraction_reply(raw)],
            "Reporter": [AIMessage(content="报告。")],
        }
    )
    async with open_connection_pool(database_url) as pool:
        graph = await build(pool, resumed)
        pending = await graph.aget_state(run_config)
        assert pending.next == ("LitResearcher",)
        result = await graph.ainvoke(
            None, await resume_config(graph, run_config, pending)
        )
        assert result["critique_passes"] == 2
        assert result["ae_comparison"].gaps == []

    async with open_connection_pool(database_url) as pool:
        graph = await build(pool, task8_model(replies={}))
        completed = await graph.aget_state(run_config)
        joined = completed.values["ae_joined_extraction"]
        assert type(joined) is EvidenceBatch
        assert joined.records == [expected]
        assert type(joined.records[0]) is AEEvidence
