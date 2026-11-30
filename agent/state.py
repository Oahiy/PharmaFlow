"""Typed channels and Send payloads for the conversation graphs."""

from operator import add
from typing import Annotated, Literal, NotRequired, Self, TypedDict

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.graph.message import add_messages
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationInfo,
    model_validator,
)

from .approvals import AnalogComparison, ApprovalDecision, ApprovalInterrupt
from .evidence.models import (
    AEComparison,
    AEIssueKind,
    AEQuery,
    AERetrievalRequest,
    EvidenceBatch,
    TrialTableCoverage,
)
from .templates import NonBlank, ScreeningTemplate

type ChatMessage = Annotated[
    HumanMessage | AIMessage | ToolMessage, Field(discriminator="type")
]
type TaskKind = Literal["lit", "mol"]
AE_SUPPLEMENT_ID = "ae-supplement"


class HistorySummary(BaseModel):
    text: str
    through: int
    ids: list[str]


class TurnInput(TypedDict):
    messages: Annotated[list[ChatMessage], add_messages]
    step_count: int
    max_steps: int


class AgentState(TurnInput):
    summary: NotRequired[HistorySummary | None]
    recalled_template: NotRequired[ScreeningTemplate | None]


class Subtask(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: NonBlank
    kind: TaskKind
    goal: NonBlank
    tools: list[NonBlank]


class Plan(BaseModel):
    """Independent subtasks to dispatch in parallel."""

    model_config = ConfigDict(extra="forbid")

    tasks: list[Subtask] = Field(
        description=(
            "Subtasks launched concurrently in the same superstep; workers cannot "
            "see each other's outputs. Never split dependent steps (e.g. querying a "
            "trial's AE table to discover the generic drug name before calling "
            "get_label_section, or discovering NCT IDs before querying AE tables) "
            "or user-ordered sequences ('after reading...', 'in trial order...') "
            "into separate subtasks; merge them into one subtask with all required "
            "tools. Prefer a single lit subtask for one clinical-safety question."
        )
    )
    ae_query: AEQuery | None = Field(
        default=None,
        description=(
            "Enables structured AE rate extraction and comparability/conflict "
            "checking over PubMed abstracts, ClinicalTrials.gov AE tables, and "
            "label adverse_reactions_table. MUST be populated (even when specific "
            "tools are named) whenever the user names one or more drugs and asks "
            "to verify/calculate an AE rate or assess cross-source comparability "
            "or conflicts. Use only user-requested English AE terms (never expand "
            "synonyms; use [] for overall/summary AE rates), and leave phase, "
            "severity, or attribution null when compared sources differ on that "
            "dimension. MUST be null when only searching narrative label warning "
            "prose (e.g. warnings_and_cautions subgroups), when starting with "
            "trial/drug discovery without rate/comparability assessment, or for "
            "non-AE tasks."
        ),
    )

    @model_validator(mode="after")
    def check_tasks(self, info: ValidationInfo) -> Self:
        task_ids = [task.id for task in self.tasks]
        if len(task_ids) != len(set(task_ids)):
            raise ValueError(f"子任务 ID 重复：{task_ids!r}")
        if AE_SUPPLEMENT_ID in task_ids:
            raise ValueError(f"子任务 ID {AE_SUPPLEMENT_ID} 为系统保留。")
        if sum(task.kind == "mol" for task in self.tasks) > 1:
            raise ValueError("最多允许一个 mol 子任务。")
        if self.ae_query is not None and not any(
            task.kind == "lit" for task in self.tasks
        ):
            raise ValueError("ae_query 需要至少一个 lit 子任务。")
        assert info.context is not None
        names: dict[TaskKind, set[str]] = info.context["tool_names"]
        for task in self.tasks:
            invalid = set(task.tools) - names[task.kind]
            if invalid:
                raise ValueError(
                    f"子任务 {task.id} 的 {task.kind} 工具无效：{sorted(invalid)!r}"
                )
        return self


class CriticIssue(BaseModel):
    subtask_id: str
    kind: Literal["missing_result", "unverified_ids"] | AEIssueKind
    ids: list[str]
    request: AERetrievalRequest | TrialTableCoverage | None = None

    @model_validator(mode="after")
    def check_request(self) -> Self:
        ae_issue = self.kind not in {"missing_result", "unverified_ids"}
        if ae_issue != (self.request is not None):
            raise ValueError(
                f"CriticIssue {self.kind} 的 request 必须{'有值' if ae_issue else '为 None'}。"
            )
        if (self.kind == "trial_table_truncated") != isinstance(
            self.request, TrialTableCoverage
        ):
            raise ValueError(f"CriticIssue {self.kind} 的 request 类型不匹配。")
        return self


class WorkerResult(BaseModel):
    subtask_id: str
    conclusion: str | None
    cited_ids: list[str]
    observed_ids: list[str]
    messages: list[ChatMessage]
    summary: HistorySummary | None
    extraction: EvidenceBatch | None = None
    analog_comparison: AnalogComparison | None = None
    confirmed_template: ScreeningTemplate | None = None


class DialogueHistory(TypedDict):
    summary: HistorySummary | None
    messages: list[ChatMessage]


class WorkerInput(TypedDict):
    subtask: Subtask
    history: DialogueHistory
    feedback: list[CriticIssue]
    attempt: int
    worker_messages: Annotated[list[ChatMessage], add_messages]
    worker_summary: HistorySummary | None
    worker_steps: int
    worker_max_steps: int
    # Pending sends from before AE extraction have neither field.
    ae_query: NotRequired[AEQuery | None]
    extraction: NotRequired[EvidenceBatch | None]
    recalled_template: NotRequired[ScreeningTemplate | None]


class WorkerState(WorkerInput):
    result: WorkerResult
    approval_proposal: NotRequired[ApprovalInterrupt | None]
    approval_decision: NotRequired[ApprovalDecision]
    analog_comparison: NotRequired[AnalogComparison]


def merge_by_task_id(
    previous: list[WorkerResult], current: list[WorkerResult]
) -> list[WorkerResult]:
    return list(
        {result.subtask_id: result for result in (*previous, *current)}.values()
    )


class MultiState(TypedDict):
    messages: Annotated[list[ChatMessage], add_messages]
    step_count: Annotated[int, add]
    max_steps: int
    tasks: list[Subtask]
    evidence_results: Annotated[list[WorkerResult], merge_by_task_id]
    molecule_results: Annotated[list[WorkerResult], merge_by_task_id]
    turn_id: str
    summary: NotRequired[HistorySummary | None]
    critique_passes: int
    issues: list[CriticIssue]
    reporter_unverified_ids: list[str]
    ae_query: NotRequired[AEQuery | None]
    ae_comparison: AEComparison | None
    ae_requested: list[str]
    ae_joined_extraction: NotRequired[EvidenceBatch | None]
    recalled_template: NotRequired[ScreeningTemplate | None]
    template_user_id: NotRequired[str | None]


def results_by_task(state: MultiState) -> dict[str, WorkerResult]:
    return {
        result.subtask_id: result
        for result in (*state["evidence_results"], *state["molecule_results"])
    }


def ordered_results(state: MultiState) -> list[WorkerResult]:
    results = results_by_task(state)
    return [results[task.id] for task in state["tasks"] if task.id in results]
