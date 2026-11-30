from uuid import UUID, uuid4

import pytest
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore
from pydantic import ValidationError
from test_eval_scoring import call, tool_error, tool_result
from test_multi_graph import config_for

from agent.config import AgentSettings, GraphSettings
from agent.evidence.comparability import assess
from agent.graph import build_graph
from agent.skills import create_skill_tools, load_skills
from eval.cases import EvalCase, load_cases
from eval.checks import check_ae
from eval.conflicts.dataset import load_samples
from eval.judge import JudgeVerdict
from eval.presets import PRESETS, config_name
from eval.runner import execute_case
from eval.scoring import score_case
from eval.usage import AgentUsage
from mcp_servers.chem.models import EnumerateAnalogsInput
from mcp_servers.chem.tools import enumerate_analogs


@pytest.fixture(scope="module")
def cases():
    return {case.id: case for case in load_cases().cases}


@pytest.mark.parametrize(
    ("case_id", "field", "value", "message"),
    [
        ("S07", "required_sources", [" "], "required_sources"),
        ("S07", "expected_skills", ["inexistent"], "expected_skills"),
        ("C02", "expected_ae_checks", [{"type": "verdict"}], "expected_ae_checks"),
        ("A01", "hitl", None, "仅 hitl"),
        (
            "A01",
            "hitl",
            {"actions": [{"type": "reject_invalid_smiles", "smiles": "CCO"}]},
            "须提供非法",
        ),
        (
            "A01",
            "hitl",
            {
                "actions": [{"type": "approve_recommended"}],
                "verify_saved_template": True,
            },
            "要求批准时保存模板",
        ),
        (
            "A02",
            "hitl",
            {
                "actions": [
                    {
                        "type": "approve_edited",
                        "decision": {"approved_smiles": ["C\nC"]},
                    }
                ]
            },
            "非法 SMILES",
        ),
        (
            "S08",
            "seed_templates",
            [
                {"target": "KRAS-G12C", "thresholds": {}},
                {"target": "kras_g12c", "thresholds": {}},
            ],
            "同一靶点",
        ),
    ],
)
def test_case_boundary_rejects_invalid_fields(cases, case_id, field, value, message):
    with pytest.raises(ValidationError, match=message):
        EvalCase.model_validate(
            {**cases[case_id].model_dump(exclude_unset=True), field: value}
        )


def test_exceptions_without_seeded_scripts_do_not_count_as_repairs(cases):
    result = score_case(
        cases["E02"], [AIMessage(content="格式错误。请提供 NCT 加 8 位数字。")]
    )
    assert result.failure_type is None
    assert result.repair_attempts is None


@pytest.mark.parametrize("dataset_id", ["upload_derived", "candidates"])
def test_analysis_must_use_the_exported_dataset_id(cases, dataset_id):
    case = cases["M05"]
    export, analyze = case.accepted_paths[0]
    ranking = "CHEMBL4637434 2.53162\nCHEMBL5436538 2.75730\nCHEMBL4637314 2.78560"
    result = score_case(
        case,
        [
            *exchange(
                export.tool,
                "export",
                export.request,
                {
                    "dataset_id": "upload_derived",
                    "row_count": 50,
                    "invalid_rows": [],
                },
            ),
            *exchange(
                analyze.tool,
                "analyze",
                {"code": "print(data)", "dataset_ids": [dataset_id]},
                {
                    "stdout": ranking,
                    "files": [
                        {"filename": "lowest-logp.png", "media_type": "image/png"}
                    ],
                },
            ),
            AIMessage(content=ranking),
        ],
    )
    assert result.tools_correct
    assert result.failure_type == (
        None if dataset_id == "upload_derived" else "invalid_args"
    )


def test_presets_override_environment_and_have_canonical_names(monkeypatch):
    for name, value in {
        "DATABASE_URL": "postgresql://localhost/test",
        "LLM_BASE_URL": "https://example.invalid",
        "LLM_MODEL": "test",
        "LLM_API_KEY": "test",
        "LLM_CHEAP_MODEL": "summary",
        "AGENT_GRAPH_MODE": "single",
        "AGENT_SKILLS_MODE": "inline",
        "AGENT_TRIM_TOOL_FIELDS": "false",
    }.items():
        monkeypatch.setenv(name, value)
    actual = {}
    for name, preset in PRESETS.items():
        graph = AgentSettings.from_env(graph=preset).graph
        actual[name] = (
            graph.mode,
            graph.trim_tool_fields,
            graph.structured_worker_results,
            graph.summarize_history,
            graph.skills_mode,
        )
        assert config_name(graph) == name
    assert actual == {
        "single-baseline": ("single", True, True, True, "on_demand"),
        "multi-default": ("multi", True, True, True, "on_demand"),
        "multi-no-compression": ("multi", False, False, False, "on_demand"),
        "multi-skills-inline": ("multi", True, True, True, "inline"),
    }
    assert config_name(AgentSettings.from_env().graph) not in PRESETS


def exchange(tool_name, identifier, request, payload):
    result = tool_result(payload, identifier)
    result.name = tool_name
    return [
        AIMessage(content="", tool_calls=[call(tool_name, request, identifier)]),
        result,
    ]


def search_case(*, additional, expected_request):
    return EvalCase.model_validate(
        {
            "id": "search",
            "category": "single_tool",
            "question": "查证据。",
            "accepted_paths": [
                [
                    {
                        "id": "search",
                        "tool": "search_evidence",
                        "request": expected_request,
                        "allow_additional_calls": additional,
                    },
                ]
            ],
            "checks": [{"type": "answer_regex", "pattern": "出处"}],
        }
    )


@pytest.mark.parametrize(
    ("expected", "arguments", "failure"),
    [
        ({}, {"query": "free reformulation"}, None),
        (
            {"query_contains": ["SOTORASIB", "PHASE 3"]},
            {"query": "sotorasib phase 3"},
            None,
        ),
        (
            {"query_contains": ["sotorasib", "phase 3"]},
            {"query": "sotorasib"},
            "invalid_args",
        ),
        ({"query": "sotorasib"}, {"query": "Sotorasib"}, "invalid_args"),
        ({}, {}, "invalid_args"),
        ({}, {"query": " "}, "invalid_args"),
    ],
)
def test_partial_search_expectation_still_requires_a_valid_mcp_request(
    expected, arguments, failure
):
    result = score_case(
        search_case(additional=False, expected_request=expected),
        [
            *exchange("search_evidence", "first", arguments, {"results": []}),
            AIMessage(content="出处"),
        ],
    )
    assert result.failure_type == failure
    assert result.params_valid is (failure is None)


def test_empty_search_keyword_rejected_at_load_time():
    with pytest.raises(ValidationError, match="query_contains"):
        search_case(additional=False, expected_request={"query_contains": [" "]})


@pytest.mark.parametrize(
    ("allow", "arguments", "errored", "failure"),
    [
        (True, {"query": "supplemental search"}, False, None),
        (False, {"query": "sotorasib"}, False, "wrong_tool"),
        (True, {"query": " "}, False, "invalid_args"),
        (True, {"query": "supplemental search"}, True, "tool_error"),
    ],
)
def test_additional_searches_are_scored_and_retained(
    allow, arguments, errored, failure
):
    primary = {"results": [{"source_id": "36764316"}]}
    extra = {"results": [{"source_id": "40783289"}]}
    messages = [
        *exchange("search_evidence", "primary", {"query": "sotorasib"}, primary),
        *exchange("search_evidence", "extra", arguments, extra),
        AIMessage(content="两条出处。"),
    ]
    if errored:
        messages[-2] = tool_error("检索连接失败。", "extra")
    result = score_case(
        search_case(
            additional=allow, expected_request={"query_contains": ["sotorasib"]}
        ),
        messages,
    )
    assert result.failure_type == failure
    if failure is None:
        assert result.evidence == {
            "search": primary,
            "additional_calls": {"search": [extra]},
        }


@pytest.mark.parametrize("registry_first", [False, True])
def test_multiple_search_steps_can_keep_extra_calls_before_supplement(
    cases, registry_first
):
    case = cases["C01"]
    search, registry, _ = case.accepted_paths[0]
    first = {"results": [{"source_id": "36764316"}]}
    second = {"results": [{"source_id": "40783289"}]}
    extra = {"results": []}
    trial = exchange(
        registry.tool, "trial", registry.request, {"nct_id": "NCT04685135"}
    )
    methods = exchange(
        search.tool, "methods", {"query": "CodeBreaK 200 methods"}, extra
    )
    intermediate = [*trial, *methods] if registry_first else [*methods, *trial]
    result = score_case(
        case,
        [
            *exchange(search.tool, "first", {"query": "sotorasib"}, first),
            *intermediate,
            *exchange(search.tool, "second", {"query": "adagrasib"}, second),
            AIMessage(content="来源 PMID 36764316 和 PMID 40783289。"),
        ],
    )
    assert result.failure_type is None
    assert result.evidence["additional_calls"] == {"codebreak": [extra]}
    assert result.evidence["supplement"] == second


def test_invalid_mcp_request_before_supplement_still_fails(cases):
    case = cases["C01"]
    search, registry, _ = case.accepted_paths[0]
    result = score_case(
        case,
        [
            *exchange(
                search.tool,
                "first",
                {"query": "sotorasib"},
                {"results": [{"source_id": "36764316"}]},
            ),
            *exchange(
                registry.tool, "trial", registry.request, {"nct_id": "NCT04685135"}
            ),
            AIMessage(
                content="", tool_calls=[call(search.tool, {"query": " "}, "methods")]
            ),
            tool_error("检索式为空。", "methods"),
            *exchange(
                search.tool,
                "second",
                {"query": "adagrasib"},
                {"results": [{"source_id": "40783289"}]},
            ),
            AIMessage(content="来源 PMID 36764316 和 PMID 40783289。"),
        ],
    )
    assert result.failure_type == "invalid_args"
    assert result.params_valid is False
    assert result.error_detail["calls"][0]["tool_call_id"] == "methods"


@pytest.mark.parametrize("reverse", [False, True])
def test_c01_accepts_parallel_registry_and_both_search_orders(cases, reverse):
    case = cases["C01"]
    codebreak, registry, supplement = case.accepted_paths[0]
    searches = [
        call(codebreak.tool, {"query": "sotorasib"}, codebreak.id),
        call(supplement.tool, {"query": "adagrasib"}, supplement.id),
    ]
    if reverse:
        searches.reverse()
    result = score_case(
        case,
        [
            AIMessage(
                content="",
                tool_calls=[
                    *searches,
                    call(registry.tool, registry.request, registry.id),
                ],
            ),
            tool_result({"results": [{"source_id": "36764316"}]}, codebreak.id),
            tool_result({"results": [{"source_id": "40783289"}]}, supplement.id),
            tool_result({"nct_id": "NCT04685135"}, registry.id),
            AIMessage(content="来源 PMID 36764316 和 PMID 40783289。"),
        ],
    )
    assert result.tools_correct and result.params_valid
    assert result.failure_type is None


def test_m06_accepts_paper_and_registry_calls_in_the_same_message(cases):
    case = cases["M06"]
    paper, events = case.accepted_paths[0]
    result = score_case(
        case,
        [
            AIMessage(
                content="",
                tool_calls=[
                    call(events.tool, events.request, events.id),
                    call(paper.tool, {"query": "CodeBreaK 200"}, paper.id),
                ],
            ),
            tool_result(
                {
                    "nct_id": "NCT04303780",
                    "adverse_events": {
                        "serious": {"matched_count": 1, "returned_count": 1}
                    },
                },
                events.id,
            ),
            tool_result({"results": [{"source_id": "36764316"}]}, paper.id),
            AIMessage(content="pubmed:36764316:2 和 NCT04303780。"),
        ],
    )
    assert result.tools_correct and result.params_valid
    assert result.failure_type is None


@pytest.mark.parametrize(
    ("mode", "loaded", "selected"),
    [
        ("on_demand", [], False),
        ("on_demand", ["ae-comparability"], False),
        ("on_demand", ["druglike-screening", "ae-comparability"], True),
        ("inline", [], None),
    ],
)
async def test_skill_selection_is_separate_from_business_success(
    cases, mode, loaded, selected
):
    case = cases["S02"].model_copy(
        update={"expected_skills": ["druglike-screening", "ae-comparability"]}
    )
    load_skill, _ = create_skill_tools(load_skills())
    messages = []
    for skill in loaded:
        skill_call = {
            "name": "load_skill",
            "id": skill,
            "args": {"name": skill},
            "type": "tool_call",
        }
        messages.extend(
            [
                AIMessage(content="", tool_calls=[skill_call]),
                await load_skill.ainvoke(skill_call),
            ]
        )
    step = case.accepted_paths[0][0]
    messages.extend(
        exchange(
            step.tool,
            "screening",
            step.request,
            {"results": [{"passes_filter": index < 16} for index in range(50)]},
        )
    )
    messages.append(AIMessage(content="总数 50 通过 16"))
    result = score_case(case, messages, skills_mode=mode)
    assert result.failure_type is None
    assert result.skill_selected is selected
    if selected is False:
        assert result.error_detail["skills"] == sorted(
            set(case.expected_skills) - set(loaded)
        )
    else:
        assert result.error_detail is None


def test_source_recall_precedes_extraction_and_answer_rules(cases):
    case = cases["C02"]
    sample = next(
        row
        for row in load_samples()
        if row.id == "codebreak-200-severity-and-attribution"
    )
    comparison = assess(sample.query, sample.records)
    paper, registry = case.accepted_paths[0]
    messages = [
        *exchange(
            paper.tool,
            "paper",
            {"query": "sotorasib trial"},
            {"results": [{"source_id": "36764316"}]},
        ),
        *exchange(registry.tool, "trial", registry.request, {"nct_id": "NCT04303780"}),
        AIMessage(content="PMID:36764316 与 NCT04303780"),
    ]
    success = score_case(case, messages, mode="multi", ae_comparison=comparison)
    assert success.failure_type is None
    assert success.evidence["ae_comparison"]["pairs"][0]["verdict"] == "not_comparable"
    assert score_case(case, messages, mode="single").failure_type is None

    wrong_pair = comparison.model_copy(update={"pairs": []})
    wrong_extraction = score_case(
        case, messages, mode="multi", ae_comparison=wrong_pair
    )
    assert wrong_extraction.failure_type == "extraction_error"
    assert wrong_extraction.error_detail["ae_checks"][0]["type"] == "pair"

    messages[1] = tool_result(
        {"results": [], "request": {"query": "PMID:36764316"}}, "paper"
    )
    missing = score_case(case, messages, mode="multi", ae_comparison=wrong_pair)
    assert missing.failure_type == "missing_recall"
    assert missing.error_detail["missing_sources"] == ["PMID:36764316"]
    assert "ae_checks" not in missing.error_detail


def test_gap_check_requires_the_expected_drug_and_event(cases):
    sample = next(
        row for row in load_samples() if row.id == "missing-phase-3-adagrasib-aggregate"
    )
    data = cases["C01"].model_dump(exclude_unset=True)
    data["expected_ae_checks"] = [{"type": "gap", "drug": "adagrasib", "term": None}]
    (rule,) = EvalCase.model_validate(data).expected_ae_checks
    comparison = assess(sample.query, sample.records)
    assert check_ae(rule, comparison)
    assert not check_ae(rule, comparison.model_copy(update={"gaps": []}))


@pytest.mark.parametrize("case_id", ["A01", "A02", "A03"])
async def test_eval_approval_resumes_and_sends_recalculated_evidence_to_judge(
    cases, case_id, task8_model, analog_replies, analog_tools
):
    case = cases[case_id]
    step = case.accepted_paths[0][0]
    original = enumerate_analogs(EnumerateAnalogsInput.model_validate(step.request))
    first, second, *_ = original.analogs
    replies = analog_replies(
        parent=original.parent.smiles,
        rationale=f"优先考虑 `{second.smiles}`，备选 `{first.smiles}`。",
    )
    replies["MolAnalyst"][0].tool_calls[0]["args"]["request"] = step.request
    model = task8_model(replies=replies)
    tools, calls = analog_tools
    store = InMemoryStore()
    graph = build_graph(
        model,
        tools,
        InMemorySaver(),
        settings=GraphSettings(mode="multi"),
        extraction_model=model,
        store=store,
    )
    config = config_for(graph)
    expected = "COc1ccc(-c2ccc(O)cc2)cc1" if case_id == "A02" else second.smiles
    judged = []

    async def judge(judged_case, answer, evidence):
        judged.append((judged_case.id, answer, evidence["analog_comparison"]))
        return JudgeVerdict(
            coverage=True, grounded=True, correct_scope=True, reason="通过"
        )

    result = await execute_case(
        case,
        graph=graph,
        judge=judge,
        config=config,
        thread_id=UUID(config["configurable"]["thread_id"]),
        trace_id=uuid4().hex,
        usage=AgentUsage(),
        tools_by_name={tool.name: tool for tool in tools},
    )
    assert result.success and result.judge_score == 3
    assert len(model.received["MolAnalyst"]) == 2
    assert len(calls["enumerate_analogs"]) == 1
    (properties,) = calls["compute_properties"]
    (screening,) = calls["filter_druglike"]
    assert properties.smiles == screening.smiles == [expected]
    ((judged_id, answer, comparison),) = judged
    assert judged_id == case_id
    assert comparison["approved"][0]["smiles"] == expected
    assert comparison["approved"][0]["edited"] is (case_id == "A02")
    assert ("人工编辑后批准" in answer) is (case_id == "A02")
    state = await graph.aget_state(config)
    assert not state.interrupts
    (mol_result,) = state.values["molecule_results"]
    assert second.smiles in mol_result.conclusion
    assert first.smiles in mol_result.conclusion
    assert "已按人工确认的 SMILES 重算分子性质" in mol_result.conclusion
    item = await store.aget(
        (config["configurable"]["user_id"], "templates"), "KRAS G12C"
    )
    assert (item is not None) is (case_id == "A03")


@pytest.mark.parametrize("mode", ["single", "multi"])
async def test_eval_approval_distinguishes_missing_tools_and_missing_recommendation(
    cases, mode, task8_model, analog_replies, analog_tools
):
    case = cases["A01"]
    request = case.accepted_paths[0][0].request
    replies = analog_replies(parent=request["smiles"])
    replies["MolAnalyst"][0].tool_calls[0]["args"]["request"] = request
    replies["single"] = [AIMessage(content="已给出候选建议。")]
    model = task8_model(replies=replies)
    tools, _ = analog_tools
    graph = build_graph(
        model,
        tools,
        InMemorySaver(),
        settings=GraphSettings(mode=mode),
        extraction_model=model,
    )
    config = config_for(graph)

    async def judge(*_):
        pytest.fail("审批失败时不应调用 Judge。")

    result = await execute_case(
        case,
        graph=graph,
        judge=judge,
        config=config,
        thread_id=UUID(config["configurable"]["thread_id"]),
        trace_id=uuid4().hex,
        usage=AgentUsage(),
        tools_by_name={tool.name: tool for tool in tools},
    )
    assert result.failure_type == ("wrong_tool" if mode == "single" else "rule_failed")
    assert result.tools_correct is (mode == "multi")
    assert ("审批中断" if mode == "single" else "模型推荐项") in result.error_detail[
        "hitl"
    ]
