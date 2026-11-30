"""Execute a replay suite serially with independent checkpoints and traces."""

import os
import traceback
from contextlib import aclosing
from dataclasses import replace
from http import HTTPStatus
from pathlib import Path
from time import perf_counter_ns
from urllib.parse import parse_qsl, quote, quote_plus, unquote, urlsplit
from uuid import UUID, uuid4, uuid5

from anyio import BrokenResourceError, ClosedResourceError, EndOfStream
from docker.errors import DockerException
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool
from langfuse import Langfuse
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command, StateSnapshot
from mcp.shared.exceptions import McpError
from openai import (
    APIConnectionError,
    APIStatusError,
    AuthenticationError,
    InternalServerError,
    PermissionDeniedError,
    RateLimitError,
)
from psycopg import Error as DatabaseError
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import DictRow
from pydantic import BaseModel, JsonValue
from requests.exceptions import ConnectionError as DockerConnectionError
from requests.exceptions import ReadTimeout

from agent.approvals import ApprovalDecision, ApprovalInterrupt
from agent.config import AgentSettings, SkillsMode, git_commit
from agent.graph import build_graph, is_multi_graph, turn_recursion_limit
from agent.mcp_client import open_mcp_tools
from agent.persistence import open_connection_pool, setup_checkpointer, setup_store
from agent.skills import load_skills
from agent.state import MultiState, TurnInput, WorkerState, ordered_results
from agent.templates import ScreeningTemplate, template_user_id
from agent.tracing import LANGFUSE_KEYS, CallbackFactory, trace_config
from mcp_servers.chem.models import ExportPropertiesResult
from mcp_servers.lit.config import DEFAULT_RECORDINGS_DIR, LitSettings
from rag.config import RagSettings
from sandbox.models import RUN_PYTHON
from sandbox.tool import create_run_python_tool, is_repairable_failure, sandbox_config

from .cases import (
    CASE_DIRECTORY,
    ApproveEdited,
    EvalCase,
    RejectInvalidSmiles,
    load_cases,
)
from .judge import Judge, JudgeParseError
from .provenance import run_config
from .results import CaseResult
from .scoring import ExceptionDetail, multi_score_messages, score_case
from .storage import finish_run, read_summary, save_result, setup_schema, start_run
from .usage import AgentUsage

MAX_STEPS = 10
_MODEL_SERVICE_ERRORS = (
    APIConnectionError,
    AuthenticationError,
    InternalServerError,
    PermissionDeniedError,
    RateLimitError,
)
_INFRASTRUCTURE_ERRORS = (
    DatabaseError,
    McpError,
    BrokenResourceError,
    ClosedResourceError,
    EndOfStream,
    DockerException,
    DockerConnectionError,
    ReadTimeout,
)
_CREDENTIAL_QUERY_FIELDS = frozenset(
    {
        "access_token",
        "api_key",
        "apikey",
        "authorization",
        "client_secret",
        "key",
        "password",
        "secret",
        "secret_key",
        "sig",
        "signature",
        "token",
    }
)


def model_service_error(exc: BaseException) -> bool:
    return isinstance(exc, _MODEL_SERVICE_ERRORS) or (
        isinstance(exc, APIStatusError)
        and exc.status_code == HTTPStatus.PAYMENT_REQUIRED
    )


def infrastructure_error(exc: BaseException) -> bool:
    if isinstance(exc, BaseExceptionGroup):
        return any(infrastructure_error(error) for error in exc.exceptions)
    return isinstance(exc, _INFRASTRUCTURE_ERRORS) or model_service_error(exc)


def describe_exception(exc: Exception) -> ExceptionDetail:
    return {
        "type": type(exc).__name__,
        "message": str(exc),
        "traceback": "".join(traceback.format_exception(exc)),
    }


def secret_values(settings: AgentSettings) -> tuple[str, ...]:
    database_url = settings.database_url.get_secret_value()
    endpoint = urlsplit(str(settings.llm.base_url))
    query = parse_qsl(endpoint.query)
    secrets = (
        database_url,
        conninfo_to_dict(database_url).get("password"),
        settings.llm.api_key.get_secret_value(),
        unquote(endpoint.password) if endpoint.password is not None else None,
        # Preserve unrelated occurrences of ordinary query values in diagnostics.
        *(f"{name}={value}" for name, value in query),
        *(part for part in endpoint.query.split("&") if "=" in part),
        *(
            value
            for name, value in query
            if name.casefold().replace("-", "_") in _CREDENTIAL_QUERY_FIELDS
        ),
        *(os.getenv(name) for name in LANGFUSE_KEYS),
    )
    variants = {
        encoded
        for secret in secrets
        if secret
        for encoded in (secret, quote(secret, safe=""), quote_plus(secret))
    }
    return tuple(sorted(variants, key=len, reverse=True))


def redact_text(value: str, secrets: tuple[str, ...]) -> str:
    for secret in secrets:
        value = value.replace(secret, "[redacted]")
    return value


def redact(value: JsonValue, secrets: tuple[str, ...]) -> JsonValue:
    if isinstance(value, str):
        return redact_text(value, secrets)
    if isinstance(value, dict):
        return {
            redact_text(key, secrets): redact(item, secrets)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact(item, secrets) for item in value]
    return value


async def _seed_call(
    tool: BaseTool, request: BaseModel, config: RunnableConfig
) -> tuple[AIMessage, ToolMessage]:
    message_id = str(uuid4())
    seed = AIMessage(
        id=message_id,
        content="",
        tool_calls=[
            {
                "name": tool.name,
                "args": {"request": request.model_dump(mode="json")},
                "id": f"initial-{uuid4().hex}",
                "type": "tool_call",
            }
        ],
    )
    if tool.name == RUN_PYTHON:
        config = sandbox_config(config, message_id, final_repair=False)
    return seed, await tool.ainvoke(seed.tool_calls[0], config)


async def execute_case(
    case: EvalCase,
    *,
    graph: CompiledStateGraph,
    judge: Judge,
    thread_id: UUID,
    trace_id: str,
    config: RunnableConfig,
    usage: AgentUsage,
    tools_by_name: dict[str, BaseTool],
    skills_mode: SkillsMode = "on_demand",
) -> CaseResult:
    store = graph.store
    user_id = template_user_id(config)
    if case.seed_templates:
        assert store is not None and user_id is not None
        for template in case.seed_templates:
            await store.aput(
                (user_id, "templates"),
                template.target,
                template.model_dump(mode="json"),
            )
    messages: list[AnyMessage] = [HumanMessage(content=case.question)]
    if case.initial_export_properties is not None:
        seed, exported = await _seed_call(
            tools_by_name["export_properties"], case.initial_export_properties, config
        )
        if exported.status != "success":
            raise RuntimeError(f"用例 {case.id} 的预置性质导出失败：{exported.text}")
        properties = ExportPropertiesResult.model_validate(
            exported.artifact["structured_content"]
        )
        if properties.dataset_id is None:
            raise RuntimeError(
                f"用例 {case.id} 的预置性质导出没有有效行：{exported.text}"
            )
        case = case.bind_property_export(properties.dataset_id)
        messages.extend([seed, exported])
    if case.initial_run_python is not None:
        seed, failure = await _seed_call(
            tools_by_name[RUN_PYTHON], case.initial_run_python, config
        )
        expected = case.initial_failure
        assert expected is not None
        if is_repairable_failure(failure):
            output = failure.artifact["structured_content"]
            matches = output["error"]["kind"] == expected.kind and (
                expected.stderr_contains is None
                or expected.stderr_contains in output["stderr"]
            )
        else:
            matches = False
        if not matches:
            raise RuntimeError(
                f"用例 {case.id} 的预置脚本未产生预期失败 {expected.model_dump_json()}：{failure.text}"
            )
        messages.extend([seed, failure])
    scored_from = len(messages)
    turn: TurnInput | Command = {
        "messages": messages,
        "step_count": 0,
        "max_steps": MAX_STEPS,
    }
    multi_state: MultiState | None = None
    multi = is_multi_graph(graph)
    agent_exception = None
    hitl_error = None
    snapshot = None
    saved_template: ScreeningTemplate | None = None
    actions = [] if case.hitl is None else case.hitl.actions
    start = perf_counter_ns()
    for index in range(len(actions) + 1):
        try:
            async with aclosing(
                graph.astream(turn, config, stream_mode="values")
            ) as stream:
                async for state in stream:
                    if multi:
                        multi_state = state
                    else:
                        messages = state["messages"]
        except Exception as exc:
            if infrastructure_error(exc):
                raise
            agent_exception = exc
            break

        snapshot = await graph.aget_state(config)
        if not snapshot.interrupts:
            if index < len(actions):
                hitl_error = f"缺少第 {index + 1} 次审批中断。"
            break
        if index == len(actions):
            hitl_error = f"出现未预期的第 {index + 1} 次审批中断。"
            break
        (pending,) = snapshot.interrupts
        proposal = ApprovalInterrupt.model_validate(pending.value)
        error = proposal.validation_error
        if index == 0 and error is not None:
            hitl_error = f"首次审批中断已带有校验错误：{error}"
            break
        if index > 0 and (error is None or "非法 SMILES" not in error):
            hitl_error = f"提交非法 SMILES 后缺少预期的 validation_error：{error}"
            break

        action = actions[index]
        if isinstance(action, RejectInvalidSmiles):
            payload = {"approved_smiles": [action.smiles], "save_template": False}
        else:
            if isinstance(action, ApproveEdited):
                decision = action.decision
            else:
                candidate = next(
                    (item for item in proposal.analogs if item.recommended), None
                )
                if candidate is None:
                    hitl_error = "审批候选中缺少模型推荐项。"
                    break
                decision = ApprovalDecision(
                    approved_smiles=[candidate.smiles],
                    save_template=action.save_template,
                    template=proposal.suggested_template
                    if action.save_template
                    else None,
                )
            payload = decision.model_dump(mode="json")
            saved_template = decision.template
        turn = Command(resume={pending.id: payload})
    elapsed_ms = (perf_counter_ns() - start) // 1_000_000

    pending_worker: WorkerState | None = None
    if (
        multi
        and hitl_error is not None
        and snapshot is not None
        and snapshot.interrupts
    ):
        with_subgraphs = await graph.aget_state(config, subgraphs=True)
        (task,) = (task for task in with_subgraphs.tasks if task.interrupts)
        assert isinstance(task.state, StateSnapshot)
        pending_worker = task.state.values

    analog_comparison = None
    ae_comparison = None
    if multi_state is not None and "turn_id" in multi_state:
        ae_comparison = multi_state["ae_comparison"]
        analog_comparison = next(
            (
                result.analog_comparison
                for result in ordered_results(multi_state)
                if result.analog_comparison is not None
            ),
            None,
        )
    if case.hitl is not None and hitl_error is None and agent_exception is None:
        if analog_comparison is None:
            hitl_error = "审批结束后缺少 analog_comparison。"
        elif case.hitl.verify_saved_template:
            assert (
                store is not None and user_id is not None and saved_template is not None
            )
            item = await store.aget((user_id, "templates"), saved_template.target)
            if item is None or item.value != saved_template.model_dump(mode="json"):
                hitl_error = f"Store 未写入已批准的筛选模板 {saved_template.target}。"

    assessment = score_case(
        case,
        messages[scored_from:]
        if multi_state is None
        else multi_score_messages(multi_state, pending_worker),
        describe_exception(agent_exception) if agent_exception is not None else None,
        mode="multi" if multi else "single",
        skills_mode=skills_mode,
        ae_comparison=ae_comparison,
        analog_comparison=analog_comparison,
        hitl_error=hitl_error,
    )
    detail = {} if assessment.error_detail is None else assessment.error_detail.copy()
    if multi_state is not None and multi_state.get("reporter_unverified_ids"):
        detail["reporter_unverified_ids"] = multi_state["reporter_unverified_ids"]
    result = CaseResult(
        case_id=case.id,
        thread_id=thread_id,
        trace_id=trace_id,
        elapsed_ms=elapsed_ms,
        input_tokens=usage.input_tokens,
        tools_correct=assessment.tools_correct,
        params_valid=assessment.params_valid,
        skill_selected=assessment.skill_selected,
        failure_type=assessment.failure_type,
        error_detail=detail if detail else None,
        repair_attempts=assessment.repair_attempts,
    )
    if case.judge is None or not result.success:
        return result

    assert assessment.answer is not None
    try:
        verdict = await judge(case, assessment.answer, assessment.evidence)
    except JudgeParseError as exc:
        return replace(
            result,
            failure_type="judge_parse_error",
            error_detail={**detail, "exception": dict(describe_exception(exc))},
        )
    except Exception as exc:
        if infrastructure_error(exc):
            raise
        return replace(
            result,
            failure_type="judge_call_error",
            error_detail={**detail, "exception": dict(describe_exception(exc))},
        )
    score = verdict.score
    if score < case.judge.threshold:
        return replace(
            result,
            judge_score=score,
            failure_type="judge_below_threshold",
            error_detail={**detail, "judge": verdict.model_dump(mode="json")},
        )
    return replace(result, judge_score=score)


async def run_suite(
    settings: AgentSettings,
    *,
    tag: str,
    model: BaseChatModel,
    summary_model: BaseChatModel | None = None,
    extraction_model: BaseChatModel | None = None,
    judge: Judge,
    callback_factory: CallbackFactory,
    case_directory: Path = CASE_DIRECTORY,
    recordings_dir: Path = DEFAULT_RECORDINGS_DIR,
) -> tuple[UUID, list[DictRow]]:
    suite = load_cases(case_directory)
    skills = load_skills()
    lit = LitSettings(mode="replay", recordings_dir=recordings_dir.resolve())
    rag = RagSettings.from_env()
    lit_env = {
        "LIT_MCP_MODE": lit.mode,
        "LIT_MCP_RECORDINGS_DIR": str(lit.recordings_dir),
        "NCBI_API_KEY": "",
        "QDRANT_URL": str(rag.qdrant_url),
        "FASTEMBED_CACHE_PATH": str(rag.cache_path),
    }
    run_id, run_user_id = uuid4(), uuid4()
    commit = git_commit()
    secrets = secret_values(settings)

    async with open_connection_pool(settings.database_url.get_secret_value()) as pool:
        checkpointer = await setup_checkpointer(pool)
        store = await setup_store(pool)
        async with pool.connection() as conn:
            await setup_schema(conn)
        model_error = None
        async with open_mcp_tools(lit_env=lit_env, force_stdio=True) as tools:
            agent_tools = [*tools, create_run_python_tool()]
            config = run_config(
                settings=settings,
                suite=suite,
                lit=lit,
                max_steps=MAX_STEPS,
                commit=commit,
                tools=agent_tools,
                skills=skills,
            )
            tools_by_name = {tool.name: tool for tool in agent_tools}
            graph = build_graph(
                model,
                agent_tools,
                checkpointer,
                settings=settings.graph,
                summary_model=summary_model,
                extraction_model=extraction_model,
                skills=skills,
                store=store,
            )
            async with pool.connection() as conn:
                await start_run(
                    conn,
                    run_id=run_id,
                    user_id=run_user_id,
                    tag=tag,
                    git_commit=commit,
                    config=config,
                    cases=[
                        {"case_id": case.id, "category": case.category}
                        for case in suite.cases
                    ],
                )
            print(f"run_id {run_id}", flush=True)

            for case in suite.cases:
                thread_id = uuid4()
                case_user_id = uuid5(run_user_id, case.id)
                trace_id = Langfuse.create_trace_id()
                usage = AgentUsage()
                invocation = trace_config(
                    [callback_factory(trace_id), usage],
                    thread_id=thread_id,
                    user_id=run_user_id,
                    tags=[tag, commit],
                )
                invocation["configurable"] = {
                    "thread_id": str(thread_id),
                    "user_id": str(case_user_id),
                }
                invocation["recursion_limit"] = turn_recursion_limit(graph, MAX_STEPS)
                try:
                    result = await execute_case(
                        case,
                        graph=graph,
                        judge=judge,
                        thread_id=thread_id,
                        trace_id=trace_id,
                        config=invocation,
                        usage=usage,
                        tools_by_name=tools_by_name,
                        skills_mode=settings.graph.skills_mode,
                    )
                except (APIConnectionError, APIStatusError) as exc:
                    if not model_service_error(exc):
                        raise
                    # Close the MCP task groups before propagating the provider error.
                    model_error = exc
                    break
                if result.error_detail is not None:
                    result = replace(
                        result,
                        error_detail={
                            key: redact(value, secrets)
                            for key, value in result.error_detail.items()
                        },
                    )
                async with pool.connection() as conn:
                    await save_result(conn, run_id, result)

        if model_error is not None:
            raise model_error
        async with pool.connection() as conn:
            await finish_run(conn, run_id)
            return run_id, await read_summary(conn, run_id)
