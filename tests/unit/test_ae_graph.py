import pytest
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.serde import _msgpack
from pydantic import ValidationError
from test_multi_graph import config_for, payload, request, task, turn

from agent.config import GraphSettings
from agent.evidence.models import (
    AEComparison,
    AEEvidence,
    AEQuery,
    AERetrievalRequest,
    EvidenceBatch,
    TrialTableCoverage,
)
from agent.graph import build_graph, resume_config
from agent.mcp_client import MCP_LIT_MODE
from agent.multi import (
    AE_LIT_PROMPT,
    AE_LIVE_GUIDANCE,
    AE_REPLAY_GUIDANCE,
    AE_REPORTER_PROMPT,
)
from agent.state import CriticIssue, Plan, Subtask
from mcp_servers.lit.models import (
    PubMedArticle,
    PubMedSearchInput,
    PubMedSearchResult,
    TextExcerpt,
    TrialSearchInput,
    TrialSearchResult,
    TrialSummary,
)

LIT = task("lit", "search_evidence", "get_trial_adverse_events")
SOTORASIB_QUERY = {
    "drugs": ["AMG-510", "LUMAKRAS"],
    "terms": [],
    "indication": "NSCLC",
    "phase": "PHASE3",
    "severity": "grade_3_or_higher",
    "attribution": "treatment_related",
}
TWO_DRUG_QUERY = SOTORASIB_QUERY | {"drugs": ["sotorasib", "adagrasib"]}


def paper(pmid, call_id=None):
    return (
        "search_evidence",
        pmid if call_id is None else call_id,
        {"request": {"query": pmid}},
    )


def trial(nct_id, *, call_id=None, **filters):
    return (
        "get_trial_adverse_events",
        nct_id if call_id is None else call_id,
        {"request": {"nct_id": nct_id, **filters}},
    )


def build(model, tools):
    return build_graph(
        model,
        tools,
        InMemorySaver(),
        settings=GraphSettings(mode="multi"),
        extraction_model=model,
    )


@pytest.mark.parametrize("active", [False, True])
async def test_only_ae_turn_has_extract_node_and_typed_checkpoint(
    active, task8_model, plan_reply, ae_tools, annotated_pubmed_record, extraction_reply
):
    raw = annotated_pubmed_record("36764316")[1]
    model = task8_model(
        replies={
            "Planner": [
                plan_reply(
                    LIT, task("mol"), ae_query=SOTORASIB_QUERY if active else None
                )
            ],
            "LitResearcher": [
                request(paper("36764316")),
                AIMessage(content="见 PMID:36764316。"),
            ],
            "AEExtractor": [extraction_reply(raw)] if active else [],
            "MolAnalyst": [AIMessage(content="已记录。")],
            "Reporter": [AIMessage(content="报告。")],
        }
    )
    graph = build(model, ae_tools)
    config = config_for(graph)
    nodes = []
    async for event in graph.astream_events(turn("查证据"), config, version="v2"):
        if event["event"] == "on_chain_start" and event["name"] in {
            "extract",
            "finalize",
        }:
            nodes.append((event["metadata"]["subtask_id"], event["name"]))
        if (
            event["event"] == "on_chat_model_start"
            and event["metadata"].get("pharmaflow_model_role") == "extractor"
        ):
            assert event["metadata"]["subtask_id"] == "lit"

    expected = (
        [("lit", "extract"), ("lit", "finalize")] if active else [("lit", "finalize")]
    )
    assert [item for item in nodes if item[0] == "lit"] == expected
    assert [item for item in nodes if item[0] == "mol"] == [("mol", "finalize")]
    state = (await graph.aget_state(config)).values
    (result,) = state["evidence_results"]
    assert state["molecule_results"][0].extraction is None
    worker_system = model.received["LitResearcher"][0][0][0]
    reporter_system = model.received["Reporter"][0][0][0]
    assert (AE_LIT_PROMPT in worker_system.text) is active
    assert (AE_REPORTER_PROMPT in reporter_system.text) is active
    if active:
        assert _msgpack.STRICT_MSGPACK_ENABLED
        assert type(state["ae_query"]) is AEQuery
        assert state["ae_query"].drugs == ["sotorasib"]
        assert payload(worker_system, "ae_query")["drugs"] == ["sotorasib"]
        assert type(result.extraction) is EvidenceBatch
        (record,) = result.extraction.records
        assert type(record) is AEEvidence
        assert record.affected == 56
        assert result.extraction.through == len(result.messages)
        assert len(model.received["AEExtractor"]) == 1
    else:
        assert state["ae_query"] is None
        assert result.extraction is None
        assert "AEExtractor" not in model.received
        assert 'kind="ae_query"' not in worker_system.text


@pytest.mark.parametrize("mode", ["replay", "live"])
async def test_ae_prompts_reflect_lit_mode(
    mode, task8_model, plan_reply, ae_tools, annotated_pubmed_record, extraction_reply
):
    for tool in ae_tools:
        assert tool.metadata is not None
        tool.metadata[MCP_LIT_MODE] = mode
    _, raw = annotated_pubmed_record("36764316")
    model = task8_model(
        replies={
            "Planner": [plan_reply(LIT, ae_query=SOTORASIB_QUERY)],
            "LitResearcher": [
                request(paper("36764316")),
                AIMessage(content="见 PMID:36764316。"),
            ],
            "AEExtractor": [extraction_reply(raw)],
            "Reporter": [AIMessage(content="报告。")],
        }
    )
    graph = build(model, ae_tools)
    await graph.ainvoke(turn("核查试验不良事件发生率"), config_for(graph))
    for role in ("Planner", "LitResearcher"):
        system = model.received[role][0][0][0].text
        assert (AE_REPLAY_GUIDANCE in system) is (mode == "replay")
        assert (AE_LIVE_GUIDANCE in system) is (mode == "live")


async def test_resumes_older_planned_turn_without_ae_channels(task8_model, ae_tools):
    model = task8_model(
        replies={
            "LitResearcher": [AIMessage(content="已记录。")],
            "Reporter": [AIMessage(content="普通查表答复。")],
        }
    )
    graph = build(model, ae_tools)
    config = config_for(graph)
    await graph.aupdate_state(
        config,
        {
            "messages": [HumanMessage(content="查表", id="older-turn")],
            "tasks": [Subtask.model_validate(task("lit"))],
            "step_count": 0,
            "max_steps": 1,
            "evidence_results": [],
            "molecule_results": [],
            "summary": None,
            "issues": [],
            "critique_passes": 0,
            "reporter_unverified_ids": [],
            "turn_id": "older-turn",
        },
        as_node="Planner",
    )
    snapshot = await graph.aget_state(config)
    assert "ae_query" not in snapshot.values
    assert snapshot.next == ("LitResearcher",)
    output = await graph.ainvoke(None, await resume_config(graph, config, snapshot))
    assert output["evidence_results"][0].extraction is None
    assert output["messages"][-1].text == "普通查表答复。"


@pytest.mark.parametrize(
    ("kind", "ids"),
    [("missing_result", []), ("unverified_ids", ["NCT00000000"])],
)
async def test_resumes_older_critic_issue_without_request(
    task8_model, ae_tools, kind, ids
):
    model = task8_model(
        replies={
            "LitResearcher": [AIMessage(content="已修订。")],
            "Reporter": [AIMessage(content="已完成。")],
        }
    )
    graph = build(model, ae_tools)
    config = config_for(graph)
    legacy_issue = CriticIssue.model_construct(subtask_id="lit", kind=kind, ids=ids)
    del legacy_issue.request
    assert "request" not in legacy_issue.model_dump()
    await graph.aupdate_state(
        config,
        {
            "messages": [HumanMessage(content="查表", id="older-critic")],
            "tasks": [Subtask.model_validate(task("lit"))],
            "step_count": 0,
            "max_steps": 1,
            "evidence_results": [],
            "molecule_results": [],
            "summary": None,
            "issues": [legacy_issue],
            "critique_passes": 1,
            "reporter_unverified_ids": [],
            "turn_id": "older-critic",
        },
        as_node="Critic",
    )
    snapshot = await graph.aget_state(config)
    (restored_issue,) = snapshot.values["issues"]
    assert type(restored_issue) is CriticIssue and restored_issue.request is None
    assert snapshot.next == ("LitResearcher",)
    output = await graph.ainvoke(None, await resume_config(graph, config, snapshot))
    assert output["messages"][-1].text == "已完成。"
    assert output["issues"] == []
    messages, _ = model.received["LitResearcher"][0]
    assert payload(messages[-1], "critic_feedback") == [
        {"subtask_id": "lit", "ids": ids}
    ]


async def test_redispatched_lit_branch_only_extracts_new_tool_data(
    task8_model, plan_reply, ae_tools, annotated_pubmed_record, extraction_reply
):
    expected, raw = annotated_pubmed_record("36764316")
    model = task8_model(
        replies={
            "Planner": [plan_reply(LIT, ae_query=SOTORASIB_QUERY)],
            "LitResearcher": [
                request(paper("36764316")),
                AIMessage(content="未核实的 PMID:1234567。"),
                request(
                    paper("36764316", "repeated"),
                    paper("37098232"),
                    trial("NCT04303780"),
                ),
                AIMessage(content="核实 PMID:36764316 和 NCT04303780。"),
            ],
            "AEExtractor": [extraction_reply(raw), extraction_reply()],
            "Reporter": [AIMessage(content="报告。")],
        }
    )
    graph = build(model, ae_tools)
    updates = [
        update["LitResearcher"]["evidence_results"][0]
        async for update in graph.astream(
            turn("核查发生率"), config_for(graph), stream_mode="updates"
        )
        if "LitResearcher" in update
    ]
    first, second = updates
    assert first.extraction.records == [expected]
    assert first.extraction.through == len(first.messages) == 4
    assert second.extraction.through == len(second.messages) == 9
    assert second.extraction.documents[:1] == first.extraction.documents
    assert len(second.extraction.documents) == len(model.received["AEExtractor"]) == 2
    assert second.extraction.records[0] == expected
    assert second.extraction.records[1].source_id == "NCT04303780"


@pytest.mark.parametrize("parallel", [False, True], ids=["supplement", "parallel"])
async def test_paper_context_is_joined_across_literature_branches(
    parallel,
    task8_model,
    plan_reply,
    pubmed_excerpt_tool,
    annotated_pubmed_record,
    extraction_reply,
):
    expected, raw = annotated_pubmed_record("36764316")

    findings = request(paper("pubmed:36764316:2", "findings"))
    methods = request(paper("pubmed:36764316:1", "methods"))
    conclusion = AIMessage(content="查到 PMID:36764316。")
    tasks = [task("lit", "search_evidence", task_id="first")]
    replies = [findings, conclusion, methods, conclusion]
    if parallel:
        tasks.append(task("lit", "search_evidence", task_id="second"))
        replies = [findings, methods, conclusion, conclusion]
    model = task8_model(
        replies={
            "Planner": [plan_reply(*tasks, ae_query=SOTORASIB_QUERY)],
            "LitResearcher": replies,
            "AEExtractor": [extraction_reply(), extraction_reply(raw)],
            "Reporter": [AIMessage(content="已核对。")],
        }
    )
    graph = build(model, [pubmed_excerpt_tool])
    config = config_for(graph)
    result = await graph.ainvoke(turn("核查 sotorasib 严重不良事件"), config)

    assert result["critique_passes"] == (1 if parallel else 2)
    assert result["ae_comparison"].records == [expected]
    assert result["ae_comparison"].gaps == []
    assert result["issues"] == []
    assert result["ae_requested"] == ([] if parallel else ["gap:sotorasib:*"])
    calls = model.received["AEExtractor"]
    assert len(calls) == 2
    first, joined = (payload(messages[0], "document")["text"] for messages, _ in calls)
    assert "| METHODS" not in first and "| FINDINGS" in first
    assert joined.index("| METHODS") < joined.index("| FINDINGS")
    snapshot = await graph.aget_state(config)
    assert type(snapshot.values["ae_joined_extraction"]) is EvidenceBatch
    assert snapshot.values["ae_joined_extraction"].records == [expected]


async def test_extract_fits_after_worker_uses_full_budget(
    task8_model, plan_reply, ae_tools, annotated_pubmed_record, extraction_reply
):
    expected, raw = annotated_pubmed_record("36764316")
    steps = 7
    model = task8_model(
        replies={
            "Planner": [plan_reply(LIT, ae_query=SOTORASIB_QUERY)],
            "LitResearcher": [
                *(request(paper("36764316", str(index))) for index in range(steps - 1)),
                AIMessage(content="见 PMID:36764316。"),
            ],
            "AEExtractor": [extraction_reply(raw)],
            "Reporter": [AIMessage(content="报告。")],
        }
    )
    graph = build(model, ae_tools)
    output = await graph.ainvoke(
        turn("查发生率", steps=steps), config_for(graph, steps)
    )
    assert output["step_count"] == steps
    assert output["evidence_results"][0].extraction.records == [expected]


@pytest.mark.parametrize(
    ("tasks", "error"),
    [
        ([task("mol")], "至少一个 lit"),
        ([task("lit", task_id="ae-supplement")], "ae-supplement.*保留"),
    ],
)
def test_plan_rejects_ae_without_lit_and_reserved_subtask_id(tasks, error):
    with pytest.raises(ValidationError, match=error):
        Plan.model_validate(
            {"ae_query": SOTORASIB_QUERY, "tasks": tasks},
            context={"tool_names": {"lit": set(), "mol": set()}},
        )


async def test_gap_supplement_finds_missing_evidence_and_reports_comparability(
    task8_model, plan_reply, ae_tools, annotated_pubmed_record, extraction_reply
):
    sotorasib = annotated_pubmed_record("36764316")[1]
    adagrasib = annotated_pubmed_record("40783289")[1]
    model = task8_model(
        replies={
            "Planner": [plan_reply(LIT, ae_query=TWO_DRUG_QUERY)],
            "LitResearcher": [
                request(trial("NCT04685135"), paper("36764316")),
                AIMessage(content="见 NCT04685135 和 PMID:36764316。"),
                request(paper("40783289")),
                AIMessage(content="找到 PMID:40783289。"),
            ],
            "AEExtractor": [
                extraction_reply(
                    sotorasib, sotorasib | {"quotes": ["Unverifiable quote."]}
                ),
                extraction_reply(adagrasib),
            ],
            "Reporter": [AIMessage(content="报告正文。")],
        }
    )
    graph = build(model, ae_tools)
    config = config_for(graph)
    metadata = [
        (event["metadata"]["subtask_id"], event["metadata"]["subtask_attempt"])
        async for event in graph.astream_events(
            turn("对比两药发生率"), config, version="v2"
        )
        if event["event"] == "on_chat_model_start"
        and event["metadata"].get("pharmaflow_model_role") == "extractor"
    ]
    state = (await graph.aget_state(config)).values
    assert metadata == [("lit", 0), ("ae-supplement", 1)]
    assert state["critique_passes"] == 2
    assert state["issues"] == []
    assert state["ae_requested"] == ["gap:adagrasib:*"]
    task_added = state["tasks"][-1]
    assert task_added.id == "ae-supplement"
    assert task_added.tools == [tool.name for tool in ae_tools]

    feedback = model.received["LitResearcher"][2][0][-1]
    assert "按下列缺口补充检索，报告找到或仍缺失的来源" in feedback.text
    (gap,) = payload(feedback, "critic_feedback")
    assert gap["subtask_id"] == "ae-supplement"
    assert gap["kind"] == "missing_evidence"
    lookup = gap["request"]
    assert lookup["key"] == "gap:adagrasib:*"
    assert lookup["need"] == {
        "indication": "NSCLC",
        "phase": "PHASE3",
        "severity": "grade_3_or_higher",
        "attribution": "treatment_related",
    }
    assert lookup["known_trials"] == [
        {"trial_name": "KRYSTAL-12", "trial_id": "NCT04685135"}
    ]
    assert (
        "adagrasib KRYSTAL-12 grade 3 or higher treatment-related adverse events"
        in lookup["suggested_queries"]
    )
    assert lookup["near_misses"][0]["reasons"] == ["severity", "attribution"]

    comparison = state["ae_comparison"]
    assert type(comparison) is AEComparison
    assert comparison.gaps == comparison.head_to_head_trials == []
    assert len(comparison.matching_ids) == 2
    report_data = payload(model.received["Reporter"][0][0][0], "ae_comparison")
    assert report_data["matching_ids"] == comparison.matching_ids
    assert report_data["gaps"] == report_data["head_to_head_trials"] == []
    assert all(row["interval_95"] for row in report_data["records"])
    assert report_data["pairs"][0]["reasons"] == ["severity", "attribution"]

    report = state["messages"][-1].text
    lines = [line.split(" | ") for line in report.splitlines() if line.startswith("| ")]
    by_source = {cells[1]: cells for cells in lines[2:]}
    assert set(by_source) == {"PMID:36764316", "PMID:40783289", "NCT04685135"}
    assert "33%（56/169，95% CI 26.5%–40.5%）" in by_source["PMID:36764316"]
    assert "47%（140/298，95% CI 41.4%–52.6%）" in by_source["PMID:40783289"]
    assert "严重 / 全因" in by_source["NCT04685135"]
    assert "严重程度（≥3 级 / 严重）" in report
    assert "归因（治疗相关 / 全因）" in report
    assert "已检索证据中两药没有头对头试验，跨试验比较只作参考。" in report
    assert "丢弃 1 条抽取记录（引句无法在原文中核实 1 条）" in report
    assert state["reporter_unverified_ids"] == []


async def test_unfilled_gap_is_requested_once_and_reported(
    task8_model, plan_reply, ae_tools
):
    query = TWO_DRUG_QUERY | {"drugs": ["adagrasib"]}
    model = task8_model(
        replies={
            "Planner": [plan_reply(LIT, ae_query=query), plan_reply()],
            "LitResearcher": [
                request(trial("NCT04685135")),
                AIMessage(content="登记结果见 NCT04685135。"),
                AIMessage(content="仍缺少分级数据。"),
            ],
            "Reporter": [AIMessage(content="报告。"), AIMessage(content="下一轮。")],
        }
    )
    graph = build(model, ae_tools)
    config = config_for(graph)
    output = await graph.ainvoke(turn("核查 adagrasib"), config)
    assert output["critique_passes"] == 2
    assert output["ae_requested"] == ["gap:adagrasib:*"]
    assert len(model.received["LitResearcher"]) == 3
    assert output["issues"] == []
    assert output["ae_comparison"].gaps[0].drug == "adagrasib"
    report = output["messages"][-1].text
    assert "缺少 adagrasib 汇总 的证据" in report
    assert "NCT04685135 的严重程度为严重、归因为全因" in report

    next_turn = await graph.ainvoke(turn("谢谢"), config)
    assert next_turn["ae_query"] is next_turn["ae_comparison"] is None
    assert next_turn["ae_requested"] == next_turn["tasks"] == []


@pytest.mark.parametrize(
    ("term", "initial_severities", "final_severities"),
    [
        ("pneumonitis", set(), {"serious"}),
        ("pneumonia", {"non_serious"}, {"serious", "non_serious"}),
    ],
)
async def test_clipped_trial_table_is_refetched_by_term(
    term,
    initial_severities,
    final_severities,
    task8_model,
    plan_reply,
    ae_tools,
    mcp_tool,
):
    @mcp_tool("lit")
    def search_trials():
        """Search the external trial registry."""
        raise AssertionError("Replay supplements need a recorded trial ID.")

    tools = [*ae_tools, search_trials]
    for tool in tools:
        assert tool.metadata is not None
        tool.metadata[MCP_LIT_MODE] = "replay"

    nct_id = "NCT04685135"
    query = TWO_DRUG_QUERY | {
        "drugs": ["adagrasib"],
        "terms": [term],
        "severity": None,
        "attribution": "all_cause",
    }
    model = task8_model(
        replies={
            "Planner": [plan_reply(LIT, ae_query=query)],
            "LitResearcher": [
                request(trial(nct_id)),
                AIMessage(content=f"查到 {nct_id} 的登记表。"),
                request(trial(nct_id, call_id="focused", term=term)),
                AIMessage(content=f"按术语复查了 {nct_id}。"),
            ],
            "Reporter": [AIMessage(content="报告。")],
        }
    )
    graph = build(model, tools)
    config = config_for(graph)
    output = await graph.ainvoke(turn(f"核查 adagrasib 的 {term}"), config)

    original, supplemented = output["evidence_results"]
    assert {item.severity for item in original.extraction.records} == initial_severities
    assert {
        item.severity for item in supplemented.extraction.records
    } == final_severities
    comparison = output["ae_comparison"]
    assert (comparison.gaps, comparison.incomplete_trial_tables) == ([], [])
    assert {item.severity for item in comparison.records} == final_severities
    assert output["critique_passes"] == 2
    assert output["issues"] == []
    assert output["tasks"][-1].tools == [tool.name for tool in ae_tools]
    assert set(output["ae_requested"]) == {
        f"trial:{nct_id}:{category}:{term}" for category in ("serious", "other")
    }
    assert "登记表截断" not in output["messages"][-1].text
    feedback = model.received["LitResearcher"][2][0][-1]
    assert "使用 request 中给出的 nct_id、term 和 category" in feedback.text
    requests = payload(feedback, "critic_feedback")
    assert {item["kind"] for item in requests} == {"trial_table_truncated"}
    assert {
        (
            item["request"]["nct_id"],
            item["request"]["term"],
            item["request"]["category"],
        )
        for item in requests
    } == {(nct_id, term, "serious"), (nct_id, term, "other")}
    async for snapshot in graph.aget_state_history(config):
        if issues := snapshot.values.get("issues"):
            assert all(type(issue.request) is TrialTableCoverage for issue in issues)


async def test_unresolved_trial_truncation_is_reported_as_uncertain(
    task8_model, plan_reply, ae_tools
):
    nct_id = "NCT04685135"
    query = TWO_DRUG_QUERY | {
        "drugs": ["adagrasib"],
        "terms": ["pneumonitis"],
        "severity": "serious",
        "attribution": "all_cause",
    }
    model = task8_model(
        replies={
            "Planner": [plan_reply(LIT, ae_query=query)],
            "LitResearcher": [
                request(trial(nct_id)),
                AIMessage(content=f"查到 {nct_id} 的登记表。"),
                AIMessage(content="其余行未核实。"),
            ],
            "Reporter": [AIMessage(content="报告。")],
        }
    )
    graph = build(model, ae_tools)
    output = await graph.ainvoke(turn("核查严重 pneumonitis"), config_for(graph))

    assert output["critique_passes"] == 2
    assert output["ae_requested"] == [f"trial:{nct_id}:serious:pneumonitis"]
    comparison = output["ae_comparison"]
    assert comparison.gaps == []
    (table,) = comparison.incomplete_trial_tables
    assert (table.returned_count, table.matched_count) == (50, 171)
    report = output["messages"][-1].text
    assert "登记表截断，覆盖待核实" in report
    assert f"{nct_id} · adagrasib pneumonitis · 严重事件" in report
    assert "匹配 171 行，本次返回 50 行" in report
    assert "缺少 adagrasib pneumonitis 的证据" not in report


@pytest.fixture
def synthetic_pubmed(mcp_tool):
    def make(records):
        @mcp_tool("lit", response_format="content_and_artifact")
        def search_pubmed(request: dict[str, str]):
            """Return explicitly synthetic abstracts for conflict tests."""
            pmid = request["query"]
            record = records[pmid]
            article = PubMedArticle(
                pmid=pmid,
                title=f"Synthetic evidence for {record['trial']}",
                record_type="journal_article",
                abstract=TextExcerpt.from_text(
                    " ".join([record["dose"], *record["quotes"]])
                ),
            )
            payload = PubMedSearchResult(
                request=PubMedSearchInput.model_validate(request),
                total_count=1,
                returned_count=1,
                results=[article],
            )
            return payload.model_dump_json(), {
                "structured_content": payload.model_dump(mode="json")
            }

        return search_pubmed

    return make


def synthetic_call(pmid):
    return "search_pubmed", pmid, {"request": {"query": pmid}}


async def test_conflict_requests_once_and_reports_both_intervals(
    task8_model,
    plan_reply,
    ae_tools,
    annotated_pubmed_record,
    extraction_reply,
    synthetic_pubmed,
):
    raw = annotated_pubmed_record("40783289")[1] | {
        "affected": 65,
        "percent": None,
        "severity": "serious",
        "attribution": "all_cause",
        "quotes": [
            "65 of 298 adagrasib patients had serious all-cause adverse events."
        ],
    }
    pmid = "990000002"
    tool = synthetic_pubmed({pmid: raw})
    model = task8_model(
        replies={
            "Planner": [
                plan_reply(
                    task("lit", "get_trial_adverse_events", "search_pubmed"),
                    ae_query=TWO_DRUG_QUERY
                    | {
                        "drugs": ["adagrasib"],
                        "severity": "serious",
                        "attribution": "all_cause",
                    },
                )
            ],
            "LitResearcher": [
                request(trial("NCT04685135"), synthetic_call(pmid)),
                AIMessage(content=f"NCT04685135 和 PMID:{pmid}。"),
                AIMessage(content="仍需核实这两份来源。"),
            ],
            "AEExtractor": [extraction_reply(raw)],
            "Reporter": [AIMessage(content="报告。")],
        }
    )
    graph = build(model, [*ae_tools, tool])
    config = config_for(graph)
    result = await graph.ainvoke(turn("核对严重全因事件"), config)
    assert result["critique_passes"] == 2
    (pair,) = result["ae_comparison"].pairs
    assert pair.verdict == "conflict" and pair.intervals_overlap is False
    assert result["ae_requested"] == [f"conflict:{pair.left_id}:{pair.right_id}"]
    assert result["issues"] == []
    (feedback,) = payload(model.received["LitResearcher"][2][0][-1], "critic_feedback")
    assert feedback["kind"] == "unexplained_conflict"
    assert feedback["request"]["evidence_ids"] == [pair.left_id, pair.right_id]
    assert feedback["request"]["suggested_queries"][0].startswith(
        "adagrasib NCT04685135"
    )
    conflict_section = (
        result["messages"][-1].text.split("#### 冲突")[1].split("#### 口径不同")[0]
    )
    assert f"PMID:{pmid} / NCT04685135" in conflict_section
    assert "95% CI 17.5%–26.8% / 95% CI 44.4%–55.6%" in conflict_section

    requests = [
        issue.request
        async for snapshot in graph.aget_state_history(config)
        for issue in snapshot.values.get("issues", [])
        if issue.kind == "unexplained_conflict"
    ]
    assert requests and all(type(item) is AERetrievalRequest for item in requests)
    with pytest.raises(ValidationError, match="request 必须为 None"):
        CriticIssue(
            subtask_id="lit", kind="missing_result", ids=[], request=requests[0]
        )
    with pytest.raises(ValidationError, match="request 必须有值"):
        CriticIssue(subtask_id="lit", kind="missing_evidence", ids=[], request=None)


async def test_third_critic_pass_reports_new_conflicts_without_redispatch(
    task8_model,
    plan_reply,
    ae_tools,
    annotated_pubmed_record,
    extraction_reply,
    synthetic_pubmed,
):
    _, original = annotated_pubmed_record("36764316")
    variants = {
        pmid: original
        | {
            "affected": count,
            "percent": None,
            "quotes": [
                f"{count} of 169 patients in the sotorasib group had grade 3 or higher treatment-related adverse events."
            ],
        }
        for pmid, count in (("990000003", 130), ("990000004", 5))
    }
    first, second = variants
    model = task8_model(
        replies={
            "Planner": [plan_reply(LIT, ae_query=TWO_DRUG_QUERY)],
            "LitResearcher": [
                request(trial("NCT04685135"), paper("36764316")),
                AIMessage(content="已查初始来源。"),
                request(synthetic_call(first)),
                AIMessage(content="已经补充一篇摘要。"),
                request(synthetic_call(second)),
                AIMessage(content="已查第二篇摘要。"),
            ],
            "AEExtractor": [
                extraction_reply(original),
                extraction_reply(variants[first]),
                extraction_reply(variants[second]),
            ],
            "Reporter": [AIMessage(content="报告。")],
        }
    )
    graph = build(model, [*ae_tools, synthetic_pubmed(variants)])
    result = await graph.ainvoke(turn("对比两药"), config_for(graph))
    assert result["critique_passes"] == 3
    assert len(model.received["LitResearcher"]) == 6
    gap_key, conflict_key = result["ae_requested"]
    assert gap_key == "gap:adagrasib:*" and conflict_key.startswith("conflict:")
    assert result["issues"] == []
    assert (
        sum(pair.verdict == "conflict" for pair in result["ae_comparison"].pairs) == 3
    )
    conflict_section = (
        result["messages"][-1].text.split("#### 冲突")[1].split("#### 口径不同")[0]
    )
    assert f"PMID:{second}" in conflict_section
    assert len(result["tasks"]) == 2


async def test_label_rate_uses_reported_percent_and_cites_source_without_flagging_table(
    task8_model, plan_reply, ae_tools
):
    model = task8_model(
        replies={
            "Planner": [
                plan_reply(
                    task("lit", "get_label_section"),
                    ae_query=SOTORASIB_QUERY
                    | {
                        "terms": ["pneumonia"],
                        "phase": "PHASE1_PHASE2",
                        "severity": "grade_3_to_4",
                        "attribution": None,
                    },
                )
            ],
            "LitResearcher": [
                request(
                    (
                        "get_label_section",
                        "label",
                        {
                            "request": {
                                "drug": "sotorasib",
                                "fields": ["adverse_reactions_table"],
                            }
                        },
                    )
                ),
                AIMessage(content="查到说明书的不良反应表。"),
            ],
            "Reporter": [
                AIMessage(content="说明书提供 CodeBreaK 100（NCT03600883）的肺炎数据。")
            ],
        }
    )
    graph = build(model, ae_tools)
    result = await graph.ainvoke(
        turn("核查早期 NSCLC 试验的肺炎发生率"), config_for(graph)
    )
    (branch,) = result["evidence_results"]
    assert "NCT03600883" not in branch.observed_ids
    assert result["reporter_unverified_ids"] == []
    assert "AEExtractor" not in model.received
    reply = result["messages"][-1].text
    assert "以下引用未核验" not in reply
    (row,) = [
        line
        for line in reply.splitlines()
        if line.startswith("| sotorasib") and "3–4 级" in line
    ]
    assert "c80a362c-7ac3-4894-a076-0691e68ef8c1" in row
    assert "NCT03600883" in row
    assert "7%（95% CI 4.2%–11.4%，按报告百分比与 N 计算）" in row


async def test_live_non_kras_drug_extracts_pubmed_and_reports_comparison(
    task8_model, plan_reply, mcp_tool, extraction_reply
):
    quote = (
        "Grade 3 or higher treatment-related adverse events occurred in "
        "37 (13%) of 278 patients in the pembrolizumab group."
    )

    @mcp_tool("lit", response_format="content_and_artifact")
    def search_pubmed(request: dict):
        """Search PubMed."""
        structured = PubMedSearchResult(
            request=PubMedSearchInput(query=request["query"], max_results=5),
            total_count=1,
            returned_count=1,
            results=[
                PubMedArticle(
                    pmid="999001",
                    record_type="journal_article",
                    title="Pembrolizumab in Metastatic Melanoma (NCT01866319)",
                    abstract=TextExcerpt.from_text(quote),
                )
            ],
        ).model_dump(mode="json")
        return quote, {"structured_content": structured}

    search_pubmed.metadata[MCP_LIT_MODE] = "live"
    model = task8_model(
        replies={
            "Planner": [
                plan_reply(
                    task("lit", "search_pubmed"),
                    ae_query={
                        "drugs": ["pembrolizumab"],
                        "terms": [],
                        "indication": "OTHER",
                        "phase": None,
                        "severity": "grade_3_or_higher",
                        "attribution": "treatment_related",
                    },
                )
            ],
            "LitResearcher": [
                request(
                    (
                        "search_pubmed",
                        "pm-1",
                        {"request": {"query": "pembrolizumab melanoma adverse events"}},
                    )
                ),
                AIMessage(content="见 PMID:999001。"),
            ],
            "AEExtractor": [
                extraction_reply(
                    {
                        "drug": "pembrolizumab",
                        "arm": "pembrolizumab group",
                        "trial": "NCT01866319",
                        "indication": "OTHER",
                        "dose": None,
                        "combination_with": [],
                        "term": None,
                        "severity": "grade_3_or_higher",
                        "attribution": "treatment_related",
                        "affected": 37,
                        "at_risk": 278,
                        "percent": 13,
                        "quotes": [quote],
                    }
                )
            ],
            "Reporter": [AIMessage(content="核查完成，见 PMID:999001。")],
        }
    )
    graph = build(model, [search_pubmed])
    result = await graph.ainvoke(
        turn("核查 pembrolizumab 在黑色素瘤中的 ≥3 级治疗相关不良事件"),
        config_for(graph),
    )
    lit_system = model.received["LitResearcher"][0][0][0]
    assert AE_LIVE_GUIDANCE in lit_system.text
    assert payload(lit_system, "known_trials") == []
    assert result["ae_comparison"].gaps == []
    reply = result["messages"][-1].text
    assert "| pembrolizumab | PMID:999001 |" in reply
    assert "NCT01866319" in reply
    assert "37/278" in reply


async def test_cross_branch_trial_discovery_enriches_earlier_branch_records(
    task8_model, plan_reply, mcp_tool
):
    flaura_html = (
        "<table><caption>Table 8. Adverse Reactions Receiving TAGRISSO in FLAURA</caption>"
        "<thead><tr><th rowspan='2'>Adverse Reaction</th>"
        "<th colspan='2'>TAGRISSO (N=279)</th></tr>"
        "<tr><th>All Grades (%)</th><th>Grade ≥3 (%)</th></tr></thead>"
        "<tr><td>Diarrhea</td><td>58</td><td>2.2</td></tr></table>"
    )

    @mcp_tool("lit", response_format="content_and_artifact")
    def get_trial_adverse_events(request: dict):
        """Fetch trial AE table."""
        payload_data = {
            "nct_id": request["nct_id"],
            "category": "all",
            "term": request.get("term"),
            "has_results": True,
            "adverse_events": {
                "frequencyThreshold": "5",
                "timeFrame": None,
                "description": None,
                "groups": {
                    "total_count": 1,
                    "returned_count": 1,
                    "results": [
                        {
                            "nct_id": request["nct_id"],
                            "group_id": "EG000",
                            "title": "Osimertinib 80 mg",
                            "dose": "80 mg QD",
                            "deaths_num_affected": None,
                            "deaths_num_at_risk": None,
                            "serious_num_affected": 60,
                            "serious_num_at_risk": 279,
                            "other_num_affected": 250,
                            "other_num_at_risk": 279,
                        }
                    ],
                },
                "serious": {
                    "total_count": 1,
                    "matched_count": 1,
                    "returned_count": 1,
                    "results": [
                        {
                            "nct_id": request["nct_id"],
                            "term": "Diarrhoea",
                            "organ_system": "Gastrointestinal",
                            "source_vocabulary": "MedDRA",
                            "assessment_type": "SYSTEMATIC_ASSESSMENT",
                            "stats": {
                                "total_count": 1,
                                "returned_count": 1,
                                "results": [
                                    {
                                        "group_id": "EG000",
                                        "num_affected": 3,
                                        "num_at_risk": 279,
                                        "num_events": 3,
                                    }
                                ],
                            },
                        }
                    ],
                },
                "other": None,
            },
        }
        return "trial", {"structured_content": payload_data}

    @mcp_tool("lit", response_format="content_and_artifact")
    def get_label_section(request: dict):
        """Fetch openFDA label section."""
        payload_data = {
            "request": request,
            "total_count": 1,
            "returned_count": 1,
            "results": [
                {
                    "set_id": "tagrisso-set-id",
                    "effective_time": "20260101",
                    "brand_names": ["TAGRISSO"],
                    "sections": {
                        "total_count": 1,
                        "returned_count": 1,
                        "results": [
                            {
                                "status": "present",
                                "field": "adverse_reactions_table",
                                "set_id": "tagrisso-set-id",
                                "content": {
                                    "total_count": 1,
                                    "returned_count": 1,
                                    "results": [
                                        {
                                            "text": flaura_html,
                                            "original_length": len(flaura_html),
                                            "truncated": False,
                                        }
                                    ],
                                },
                            }
                        ],
                    },
                }
            ],
        }
        return "label", {"structured_content": payload_data}

    @mcp_tool("lit", response_format="content_and_artifact")
    def search_trials(request: dict):
        """Search ClinicalTrials.gov."""
        structured = TrialSearchResult(
            request=TrialSearchInput.model_validate(request),
            total_count=1,
            returned_count=1,
            results=[
                TrialSummary(
                    nct_id="NCT02296125",
                    title="AZD9291 Versus Gefitinib in Untreated Advanced NSCLC (FLAURA)",
                    overall_status="COMPLETED",
                    conditions={
                        "total_count": 1,
                        "returned_count": 1,
                        "results": ["Carcinoma, Non-Small-Cell Lung"],
                    },
                    interventions=None,
                    phases={
                        "total_count": 1,
                        "returned_count": 1,
                        "results": ["PHASE3"],
                    },
                )
            ],
        ).model_dump(mode="json")
        return "trials", {"structured_content": structured}

    tools = [get_trial_adverse_events, get_label_section, search_trials]
    for tool in tools:
        tool.metadata[MCP_LIT_MODE] = "live"

    model = task8_model(
        replies={
            "Planner": [
                plan_reply(
                    task("lit", "get_trial_adverse_events", "get_label_section"),
                    ae_query={
                        "drugs": ["osimertinib"],
                        "terms": ["diarrhea"],
                        "indication": "NSCLC",
                        "phase": "PHASE3",
                        "severity": None,
                        "attribution": None,
                    },
                )
            ],
            "LitResearcher": [
                request(
                    trial("NCT02296125", term="Diarrhoea"),
                    (
                        "get_label_section",
                        "label-1",
                        {
                            "request": {
                                "drug": "osimertinib",
                                "fields": ["adverse_reactions_table"],
                            }
                        },
                    ),
                ),
                AIMessage(content="查到 NCT02296125 和 tagrisso-set-id。"),
                request(
                    (
                        "search_trials",
                        "st-1",
                        {
                            "request": {
                                "condition": "NSCLC",
                                "drug": "osimertinib",
                                "query": "FLAURA",
                            }
                        },
                    )
                ),
                AIMessage(
                    content="已通过 search_trials 确认 NCT02296125 为 III 期 NSCLC 试验 FLAURA。"
                ),
            ],
            "Reporter": [
                AIMessage(content="核查完成，见 NCT02296125 和 tagrisso-set-id。")
            ],
        }
    )
    graph = build(model, tools)
    result = await graph.ainvoke(
        turn(
            "核查 osimertinib 在 FLAURA（NCT02296125）III 期 NSCLC 试验中的腹泻发生率"
        ),
        config_for(graph),
    )
    assert result["critique_passes"] == 2
    assert result["ae_comparison"].gaps == []
    assert len(result["ae_comparison"].matching_ids) == 3
    reply = result["messages"][-1].text
    assert "FLAURA / NCT02296125（III 期）" in reply
    assert "| 现有记录覆盖查询口径。" not in reply
    assert "现有记录覆盖查询口径。" in reply
