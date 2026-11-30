import asyncio
from uuid import uuid4

from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver

from agent.graph import build_graph, turn_recursion_limit
from agent.mcp_client import lit_env_from_process, open_mcp_tools
from agent.references import observed_ids
from eval.cases import (
    LIT_TOOLS,
    ToolCount,
    ToolMatches,
    ToolNumber,
    load_cases,
    normalize_request,
)
from eval.checks import check_tool, field_value
from eval.judge import JudgeVerdict
from eval.presets import PRESETS
from eval.runner import MAX_STEPS, execute_case
from eval.usage import AgentUsage
from mcp_servers.lit.config import DEFAULT_RECORDINGS_DIR


async def test_eval_http_paths_replay_through_stdio(monkeypatch):
    monkeypatch.setenv("LIT_MCP_MODE", "live")
    monkeypatch.setenv("LIT_MCP_RECORDINGS_DIR", "/not-the-recordings")
    replay_env = {
        **lit_env_from_process(),
        "LIT_MCP_MODE": "replay",
        "LIT_MCP_RECORDINGS_DIR": str(DEFAULT_RECORDINGS_DIR),
        "NCBI_API_KEY": "",
    }
    cases_with_http = set()
    async with asyncio.timeout(30), open_mcp_tools(lit_env=replay_env) as tools:
        by_name = {tool.name: tool for tool in tools}
        for case in load_cases().cases:
            for path_index, path in enumerate(case.accepted_paths):
                evidence = {}
                for step in path:
                    if step.tool not in LIT_TOOLS or step.expected_error is not None:
                        continue
                    references = {
                        field: field_value(evidence[ref.step], ref.path)
                        for field, ref in step.from_results.items()
                    }
                    request = {**step.request, **references}
                    assert (
                        normalize_request(step.tool, request, None)
                        == step.normalized_request
                    )
                    cases_with_http.add(case.id)
                    result = await by_name[step.tool].ainvoke(
                        {
                            "type": "tool_call",
                            "name": step.tool,
                            "id": f"{case.id}-{path_index}-{step.id}",
                            "args": {"request": request},
                        }
                    )
                    assert result.status == "success", (case.id, step.id, result.text)
                    evidence[step.id] = result.artifact["structured_content"]
                for check in case.checks:
                    if (
                        isinstance(check, (ToolMatches, ToolCount, ToolNumber))
                        and check.step in evidence
                    ):
                        assert (failure := check_tool(check, evidence)) is None, (
                            case.id,
                            failure,
                        )

    assert cases_with_http == {
        "S03",
        "S04",
        "S05",
        "S06",
        "M01",
        "M02",
        "M03",
        "M04",
        "M06",
        "M08",
        "E03",
        "C01",
        "C02",
        "C03",
        "C04",
        "C05",
    }


async def test_added_search_paths_recall_the_required_sources_from_the_local_index():
    replay_env = {
        **lit_env_from_process(),
        "LIT_MCP_MODE": "replay",
        "LIT_MCP_RECORDINGS_DIR": str(DEFAULT_RECORDINGS_DIR),
        "NCBI_API_KEY": "",
    }
    codebreak_paper = (
        "Sotorasib versus docetaxel for previously treated non-small-cell lung cancer "
        "with KRASG12C mutation (CodeBreaK 200)"
    )
    codebreak_findings = (
        codebreak_paper + " FINDINGS grade 3 or worse treatment-related adverse events"
    )
    queries = {
        "S07": [
            (
                "sotorasib label, prior immunotherapy timing and any-grade liver toxicity rates in NSCLC monotherapy",
                "label:c80a362c-7ac3-4894-a076-0691e68ef8c1:warnings_and_cautions:5.1:0",
            )
        ],
        "M06": [
            (
                codebreak_paper,
                "pubmed:36764316:2",
            )
        ],
        "M07": [
            (
                "KRYSTAL-12 randomized paper, adagrasib and docetaxel, fatal adverse events attributed to treatment",
                "pubmed:40783289:2",
            )
        ],
        "C01": [
            (
                codebreak_findings,
                "pubmed:36764316:2",
            ),
            (
                "KRYSTAL-12 phase 3 adagrasib versus docetaxel NSCLC grade 3 and above treatment-related adverse events",
                "pubmed:40783289:2",
            ),
        ],
        "C02": [
            (
                codebreak_findings,
                "pubmed:36764316:2",
            )
        ],
        "C03": [
            (
                codebreak_paper
                + " FINDINGS grade 3 or worse treatment-related diarrhoea",
                "pubmed:36764316:2",
            )
        ],
    }
    async with asyncio.timeout(30), open_mcp_tools(lit_env=replay_env) as tools:
        search = next(tool for tool in tools if tool.name == "search_evidence")
        for case in load_cases().cases:
            steps = [
                step for step in case.accepted_paths[0] if step.tool == search.name
            ]
            if not steps:
                continue
            for step, (query, citation) in zip(steps, queries[case.id], strict=True):
                assert all(
                    keyword.casefold() in query.casefold()
                    for keyword in step.normalized_request["query_contains"]
                )
                result = await search.ainvoke(
                    {
                        "type": "tool_call",
                        "name": search.name,
                        "id": f"{case.id}-{step.id}",
                        "args": {"request": {"query": query}},
                    }
                )
                assert result.status == "success", result.text
                assert citation in observed_ids([result]), (case.id, citation)


async def test_long_replay_chain_summarizes_but_keeps_all_reporter_citations(
    task8_model, plan_reply
):
    case = next(case for case in load_cases().cases if case.id == "M08")
    (path,) = case.accepted_paths
    reply = AIMessage(content="、".join(case.required_sources))
    model = task8_model(
        replies={
            "Planner": [
                plan_reply(
                    {
                        "id": "lit",
                        "kind": "lit",
                        "goal": "按顺序核对登记和说明书",
                        "tools": list(dict.fromkeys(step.tool for step in path)),
                    }
                )
            ],
            "LitResearcher": [
                *(
                    AIMessage(
                        content="",
                        tool_calls=[
                            {
                                "name": step.tool,
                                "id": step.id,
                                "args": {"request": step.request},
                            }
                        ],
                    )
                    for step in path
                ),
                reply,
            ],
            "summary": [AIMessage(content="已查得登记表和说明书。")] * len(path),
            "Reporter": [reply],
        }
    )

    async def judge(case, answer, evidence):
        assert set(evidence) == {step.id for step in path}
        return JudgeVerdict(
            coverage=True, grounded=True, correct_scope=True, reason="通过"
        )

    replay_env = {
        **lit_env_from_process(),
        "LIT_MCP_MODE": "replay",
        "LIT_MCP_RECORDINGS_DIR": str(DEFAULT_RECORDINGS_DIR),
        "NCBI_API_KEY": "",
    }
    thread_id, user_id = uuid4(), uuid4()
    async with asyncio.timeout(30), open_mcp_tools(lit_env=replay_env) as tools:
        graph = build_graph(
            model,
            tools,
            InMemorySaver(),
            settings=PRESETS["multi-default"],
            summary_model=model,
            extraction_model=model,
        )
        result = await execute_case(
            case,
            graph=graph,
            judge=judge,
            thread_id=thread_id,
            trace_id=uuid4().hex,
            config={
                "configurable": {"thread_id": str(thread_id), "user_id": str(user_id)},
                "recursion_limit": turn_recursion_limit(graph, MAX_STEPS),
            },
            usage=AgentUsage(),
            tools_by_name={tool.name: tool for tool in tools},
        )
    assert result.success and result.judge_score == 3
    assert model.received["summary"]
    reporter_messages, _ = model.received["Reporter"][0]
    assert all(
        identifier in reporter_messages[0].text for identifier in case.required_sources
    )
