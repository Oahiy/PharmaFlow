"""Score one interaction using the tool calls, their results, and the final answer."""

from collections import defaultdict
from dataclasses import dataclass
from typing import TypedDict

from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, ToolMessage
from pydantic import JsonValue, ValidationError

from agent.approvals import AnalogComparison
from agent.config import GraphMode, SkillsMode
from agent.evidence.models import AEComparison
from agent.graph import STEP_LIMIT_MESSAGE, requests_tools
from agent.references import observed_ids
from agent.skills import LOAD_SKILL, SKILL_TOOL_NAMES
from agent.state import MultiState, WorkerState, results_by_task
from sandbox.models import MAX_REPAIR_ROUNDS, RUN_PYTHON
from sandbox.tool import is_repairable_failure

from .cases import (
    LIT_TOOLS,
    EvalCase,
    ExpectedCall,
    ToolArguments,
    normalize_expected_request,
    normalize_request,
)
from .checks import check_ae, check_rules, field_value
from .results import FailureType

FAILURE_PRIORITY: tuple[FailureType, ...] = (
    "replay_miss",
    "invalid_args",
    "agent_error",
    "step_limit",
    "repair_budget_exceeded",
    "tool_error",
    "wrong_tool",
    "missing_recall",
    "extraction_error",
    "rule_failed",
    "judge_call_error",
    "judge_parse_error",
    "judge_below_threshold",
)


class ExceptionDetail(TypedDict):
    type: str
    message: str
    traceback: str


@dataclass
class ObservedCall:
    name: str | None
    id: str
    args: dict[str, JsonValue] | str | None
    message_index: int
    result: ToolMessage | None = None

    @property
    def evidence(self) -> JsonValue:
        assert self.result is not None and self.result.status == "success"
        return self.result.artifact["structured_content"]


def observed_calls(messages: list[AnyMessage]) -> list[ObservedCall]:
    calls: list[ObservedCall] = []
    pending: dict[str, ObservedCall] = {}
    for index, message in enumerate(messages):
        if isinstance(message, AIMessage):
            # Call IDs only need to be unique within one model response.
            pending = {}
            for call in (*message.tool_calls, *message.invalid_tool_calls):
                call_id = call["id"]
                assert call_id is not None
                observed = ObservedCall(call["name"], call_id, call["args"], index)
                pending[call_id] = observed
                calls.append(observed)
        elif isinstance(message, ToolMessage):
            pending[message.tool_call_id].result = message
    return calls


def multi_score_messages(
    state: MultiState, pending: WorkerState | None = None
) -> list[AnyMessage]:
    root = state["messages"]
    if "turn_id" not in state:
        return []
    question_index = next(
        index for index, message in enumerate(root) if message.id == state["turn_id"]
    )
    question = root[question_index]
    assert isinstance(question, HumanMessage)
    seeds = {
        message.id
        for message in root[question_index + 1 :]
        if isinstance(message, ToolMessage) or requests_tools(message)
    }
    results = results_by_task(state)
    messages: list[AnyMessage] = []
    for task in state["tasks"]:
        if pending is not None and pending["subtask"].id == task.id:
            branch = pending["worker_messages"]
        elif task.id in results:
            branch = results[task.id].messages
        else:
            continue
        messages.extend(message for message in branch[1:] if message.id not in seeds)
    # Only the root Reporter message can be the user-facing answer.
    final = root[-1]
    messages.append(
        final
        if isinstance(final, AIMessage) and not requests_tools(final)
        else question
    )
    return messages


def call_request(
    step: ExpectedCall,
    call: ObservedCall,
    *,
    additional: bool,
) -> dict[str, JsonValue] | str:
    if not isinstance(call.args, dict):
        return "工具参数不是 JSON 对象。"
    try:
        request = ToolArguments.model_validate(call.args).request
        return normalize_request(
            step.tool, request, None if additional else step.expected_error
        )
    except ValidationError as exc:
        return str(exc)


def parameter_error(
    step: ExpectedCall,
    actual: dict[str, JsonValue],
    references: dict[str, JsonValue],
) -> str | None:
    try:
        expected = (
            normalize_expected_request(
                step.tool, {**step.request, **references}, step.expected_error
            )
            if references
            else step.normalized_request
        )
    except ValidationError as exc:
        return str(exc)
    differences = [
        field
        for field in expected
        if field != "query_contains" and expected[field] != actual[field]
    ]
    if "query_contains" in expected:
        missing = [
            fragment
            for fragment in expected["query_contains"]
            if fragment.casefold() not in actual["query"].casefold()
        ]
        if missing:
            differences.append(f"query 缺少 {', '.join(missing)}")
    return f"参数与约束不符：{', '.join(differences)}。" if differences else None


def call_error(
    step: ExpectedCall, call: ObservedCall, *, additional: bool
) -> FailureType | None:
    result = call.result
    expected_error = None if additional else step.expected_error
    if result is None:
        return "tool_error"
    if result.status == "success":
        return "tool_error" if expected_error is not None else None

    text = result.text
    if text == STEP_LIMIT_MESSAGE:
        return "step_limit"
    if step.tool in LIT_TOOLS and expected_error is None and "回放未命中:" in text:
        return "replay_miss"
    if step.allow_repairable_failure and is_repairable_failure(result):
        return None
    if (
        expected_error == "invalid_nct_format"
        and "request.nct_id" in text
        and "string_pattern_mismatch" in text
    ):
        return None
    return "tool_error"


@dataclass
class PathAssessment:
    tools_correct: bool
    matched_steps: int
    params_valid: bool | None
    evidence: dict[str, JsonValue]
    additional_evidence: dict[str, list[JsonValue]]
    failures: set[FailureType]
    detail: dict[str, JsonValue]


def _step_references(
    step: ExpectedCall, call: ObservedCall, assigned: dict[str, ObservedCall]
) -> tuple[dict[str, JsonValue], list[str]]:
    available: dict[str, ObservedCall] = {}
    issues = []
    for dependency in sorted(step.dependencies):
        prior = assigned.get(dependency)
        if (
            prior is None
            or prior.message_index >= call.message_index
            or prior.result is None
        ):
            issues.append(f"步骤 {step.id} 在 {dependency} 返回前调用。")
        else:
            available[dependency] = prior
    references: dict[str, JsonValue] = {}
    for field, ref in step.from_results.items():
        if ref.step not in available:
            continue
        prior = available[ref.step]
        assert prior.result is not None
        try:
            if prior.result.status == "error":
                raise LookupError(prior.result.text)
            value = field_value(prior.evidence, ref.path)
            references[field] = [value] if ref.as_list else value
        except LookupError as exc:
            issues.append(
                f"步骤 {step.id} 无法从 {ref.step}.{ref.path} 取得 {field}：{exc}"
            )
    return references, issues


def assess_path(
    path: list[ExpectedCall], calls: list[ObservedCall], answer: str | None
) -> PathAssessment:
    by_tool: dict[str | None, list[ExpectedCall]] = defaultdict(list)
    for step in path:
        by_tool[step.tool].append(step)
    tool_counts: dict[str | None, int] = defaultdict(int)
    assigned: dict[str, ObservedCall] = {}
    flexible: dict[str | None, ExpectedCall] = {}
    selection_issues: list[JsonValue] = []
    call_issues: list[JsonValue] = []
    additional_evidence: dict[str, list[JsonValue]] = defaultdict(list)
    failures: set[FailureType] = set()
    for call in calls:
        if call.name in SKILL_TOOL_NAMES:
            result = call.result
            if result is None or result.status == "error":
                message = None if result is None else result.text
                failures.add(
                    "step_limit" if message == STEP_LIMIT_MESSAGE else "tool_error"
                )
                call_issues.append(
                    {
                        "step": None,
                        "tool": call.name,
                        "tool_call_id": call.id,
                        "args": call.args,
                        "parameter_error": None,
                        "tool_message": message,
                    }
                )
            continue
        steps = by_tool[call.name]
        if not steps:
            selection_issues.append(f"未预期的工具 {call.name!r}（{call.id}）。")
            if (
                call.result is not None
                and call.result.status == "error"
                and call.result.text == STEP_LIMIT_MESSAGE
            ):
                failures.add("step_limit")
            continue
        index = tool_counts[call.name]
        next_step = steps[index] if index < len(steps) else None
        extra_step = flexible.get(call.name)
        additional = False
        if extra_step is not None and (
            next_step is None
            or any(
                dependency not in assigned
                or assigned[dependency].message_index >= call.message_index
                for dependency in next_step.dependencies
            )
        ):
            step = extra_step
            additional = True
        elif next_step is not None:
            step = next_step
        else:
            step = steps[-1]
            selection_issues.append(f"工具 {call.name} 有额外调用（{call.id}）。")
        references, dependency_issues = _step_references(step, call, assigned)
        actual = call_request(step, call, additional=additional)
        if isinstance(actual, str):
            invalid = actual
        else:
            invalid = None if additional else parameter_error(step, actual, references)

        if step is next_step and extra_step is not None and invalid is not None:
            # Extra calls use the normal schema even for steps expecting an invalid NCT.
            extra_request = (
                actual
                if step.expected_error is None
                else call_request(extra_step, call, additional=True)
            )
            if not isinstance(extra_request, str):
                step = extra_step
                additional = True
                invalid = None
                _, dependency_issues = _step_references(step, call, assigned)

        if step is next_step:
            assigned[step.id] = call
            tool_counts[call.name] += 1
            if step.allow_additional_calls:
                flexible[call.name] = step

        selection_issues.extend(dependency_issues)
        execution_failure = call_error(step, call, additional=additional)
        if invalid is not None:
            failures.add("invalid_args")
        # Only a call satisfying its case constraints can show a missing recording.
        if execution_failure is not None and (
            execution_failure != "replay_miss" or invalid is None
        ):
            failures.add(execution_failure)
        if invalid is not None or execution_failure is not None:
            call_issues.append(
                {
                    "step": step.id,
                    "tool": call.name,
                    "tool_call_id": call.id,
                    "args": call.args,
                    "parameter_error": invalid,
                    "tool_message": call.result.text
                    if call.result is not None
                    else None,
                }
            )
        if additional and call.result is not None and call.result.status == "success":
            additional_evidence[step.id].append(call.evidence)

    for step in path:
        if step.id not in assigned:
            selection_issues.append(f"缺少步骤 {step.id}（{step.tool}）。")
    if not calls and answer is None:
        selection_issues.append("Agent 未给出回答或工具调用。")

    tools_correct = not selection_issues
    if not tools_correct:
        failures.add("wrong_tool")
    detail: dict[str, JsonValue] = {}
    if selection_issues:
        detail["selection"] = selection_issues
    if call_issues:
        detail["calls"] = call_issues
    return PathAssessment(
        tools_correct=tools_correct,
        matched_steps=len(assigned),
        params_valid="invalid_args" not in failures if assigned else None,
        evidence={
            step: call.evidence
            for step, call in assigned.items()
            if call.result is not None and call.result.status == "success"
        },
        additional_evidence=dict(additional_evidence),
        failures=failures,
        detail=detail,
    )


@dataclass(frozen=True)
class Assessment:
    tools_correct: bool
    params_valid: bool | None
    answer: str | None
    evidence: dict[str, JsonValue]
    failure_type: FailureType | None
    error_detail: dict[str, JsonValue] | None
    repair_attempts: int | None
    skill_selected: bool | None


def _repair_attempts(calls: list[ObservedCall]) -> int:
    return sum(
        1
        for call in calls
        if call.name == RUN_PYTHON
        and call.result is not None
        and (call.result.status == "success" or is_repairable_failure(call.result))
    )


def score_case(
    case: EvalCase,
    messages: list[AnyMessage],
    exception: ExceptionDetail | None = None,
    *,
    mode: GraphMode = "single",
    skills_mode: SkillsMode = "on_demand",
    ae_comparison: AEComparison | None = None,
    analog_comparison: AnalogComparison | None = None,
    hitl_error: str | None = None,
) -> Assessment:
    answer = None
    if messages:
        final = messages[-1]
        if isinstance(final, AIMessage) and not (
            final.tool_calls or final.invalid_tool_calls
        ):
            answer = final.text
    calls = observed_calls(messages)
    path = max(
        (assess_path(path, calls, answer) for path in case.accepted_paths),
        key=lambda assessment: (
            assessment.tools_correct,
            assessment.matched_steps,
            assessment.params_valid is True,
        ),
    )
    if exception is not None:
        path.failures.add("agent_error")
        path.detail["exception"] = dict(exception)
    if path.tools_correct:
        missing = (
            sorted(set(case.required_sources) - observed_ids(messages))
            if case.required_sources
            else []
        )
        if missing:
            path.failures.add("missing_recall")
            path.detail["missing_sources"] = missing
        elif mode == "multi":
            mismatches = [
                rule.model_dump(mode="json", exclude_unset=True)
                for rule in case.expected_ae_checks
                if not check_ae(rule, ae_comparison)
            ]
            if mismatches:
                path.failures.add("extraction_error")
                path.detail["ae_checks"] = mismatches
    if ae_comparison is not None:
        path.evidence["ae_comparison"] = ae_comparison.model_dump(mode="json")
    if analog_comparison is not None:
        path.evidence["analog_comparison"] = analog_comparison.model_dump(mode="json")
    if hitl_error is not None:
        path.failures.add("rule_failed")
        path.detail["hitl"] = hitl_error
    if answer is not None:
        rule_failures = check_rules(case.checks, path.evidence, answer)
        if rule_failures:
            path.failures.add("rule_failed")
            path.detail["rules"] = rule_failures
    elif not path.failures:
        path.failures.add("rule_failed")
        path.detail["answer"] = "Agent 未返回最终回答。"

    repair_attempts = None
    if case.initial_run_python is not None:
        repair_attempts = _repair_attempts(calls)
        if repair_attempts > MAX_REPAIR_ROUNDS:
            path.failures.add("repair_budget_exceeded")

    skill_selected = None
    if skills_mode == "on_demand" and case.expected_skills:
        loaded = {
            call.evidence["name"]
            for call in calls
            if call.name == LOAD_SKILL
            and call.result is not None
            and call.result.status == "success"
        }
        missing_skills = sorted(set(case.expected_skills) - loaded)
        skill_selected = not missing_skills
        if missing_skills:
            path.detail["skills"] = missing_skills

    if path.additional_evidence:
        path.evidence["additional_calls"] = path.additional_evidence
    failure = next((name for name in FAILURE_PRIORITY if name in path.failures), None)
    return Assessment(
        tools_correct=path.tools_correct,
        params_valid=path.params_valid,
        answer=answer,
        evidence=path.evidence,
        failure_type=failure,
        error_detail=path.detail if path.detail else None,
        repair_attempts=repair_attempts,
        skill_selected=skill_selected,
    )
