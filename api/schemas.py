"""Public request, checkpoint history, upload, structured workbench and SSE payloads."""

from collections.abc import Iterable
from typing import Annotated, ClassVar, Literal
from uuid import UUID

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.messages.tool import InvalidToolCall, ToolCall
from pydantic import AfterValidator, BaseModel, Field

from agent.approvals import AnalogComparison, ApprovalDecision, ApprovalInterrupt
from agent.evidence.comparability import evidence_interval
from agent.evidence.models import (
    AEComparison,
    AEEvidence,
    AEIssueKind,
    AEQuery,
    Attribution,
    DiscardedExtraction,
    EvidenceGap,
    Indication,
    PairFinding,
    Phase,
    Severity,
    TrialTableCoverage,
)
from agent.state import CriticIssue, Subtask
from agent.templates import ScreeningTemplate
from mcp_servers.chem.models import DatasetId
from mcp_servers.lit.models import NctId, SourceType
from sandbox.models import RUN_PYTHON, ArtifactReference


def _validate_user_id(value: str) -> str:
    if "." in value or "\x00" in value or value == "langgraph":
        raise ValueError("user_id 不可包含句点、NUL 字符或使用保留名称 langgraph。")
    return value


UserId = Annotated[
    str,
    Field(min_length=1, max_length=128, pattern=r"^\S+$"),
    AfterValidator(_validate_user_id),
]


class RunRequest(BaseModel):
    message: str = Field(min_length=1, pattern=r"\S")
    max_steps: int = Field(default=10, ge=1, le=20)
    dataset_id: DatasetId | None = None
    user_id: UserId = "default"


class ResumeRequest(BaseModel):
    user_id: UserId
    decision: ApprovalDecision


class ThreadCreated(BaseModel):
    thread_id: UUID


class HistoryMessage(BaseModel):
    content: str | list[str | dict]


class HumanHistory(HistoryMessage):
    role: Literal["human"] = "human"


class AIHistory(HistoryMessage):
    role: Literal["ai"] = "ai"
    tool_calls: list[ToolCall]
    invalid_tool_calls: list[InvalidToolCall]


class ToolHistory(HistoryMessage):
    role: Literal["tool"] = "tool"
    name: str | None
    tool_call_id: str
    status: Literal["success", "error"]
    files: list[ArtifactReference] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )


def tool_artifacts(message: ToolMessage) -> list[ArtifactReference] | None:
    if message.name == RUN_PYTHON and message.artifact is not None:
        return [
            ArtifactReference.model_validate(file) for file in message.artifact["files"]
        ]
    return None


def serialize_message(message: BaseMessage) -> HumanHistory | AIHistory | ToolHistory:
    if isinstance(message, HumanMessage):
        return HumanHistory(content=message.content)
    if isinstance(message, AIMessage):
        return AIHistory(
            content=message.content,
            tool_calls=message.tool_calls,
            invalid_tool_calls=message.invalid_tool_calls,
        )
    if isinstance(message, ToolMessage):
        return ToolHistory(
            content=message.content,
            name=message.name,
            tool_call_id=message.tool_call_id,
            status=message.status,
            files=tool_artifacts(message),
        )
    raise ValueError(f"未知会话消息类型：{message.type}")


class AEEvidenceItem(BaseModel):
    """One verified AE evidence record with quote, computed rate, and Wilson 95% CI."""

    evidence_id: str
    drug: str
    combination_with: list[str]
    source_type: SourceType
    source_id: str
    trial_id: NctId | None
    trial_name: str | None
    phase: Phase | None
    indication: Indication | None
    arm: str
    dose: str | None
    sample_size: int | None
    term: str | None
    severity: Severity
    attribution: Attribution | None
    affected: int | None
    percent: float | None
    quote: str
    rate: float
    interval_95: tuple[float, float] | None

    @classmethod
    def from_evidence(cls, record: AEEvidence) -> "AEEvidenceItem":
        return cls(
            **record.model_dump(),
            rate=record.rate,
            interval_95=evidence_interval(record),
        )


class AEComparisonPayload(BaseModel):
    """Structured AE comparison, Wilson intervals, quotes, and discarded items."""

    query: AEQuery
    records: list[AEEvidenceItem]
    matching_ids: list[str]
    pairs: list[PairFinding]
    gaps: list[EvidenceGap]
    head_to_head_trials: list[NctId]
    incomplete_trial_tables: list[TrialTableCoverage]
    discarded: list[DiscardedExtraction] = Field(default_factory=list)


def build_ae_comparison_payload(
    comparison: AEComparison,
    discarded: Iterable[DiscardedExtraction] = (),
) -> AEComparisonPayload:
    return AEComparisonPayload(
        query=comparison.query,
        records=[AEEvidenceItem.from_evidence(record) for record in comparison.records],
        matching_ids=comparison.matching_ids,
        pairs=comparison.pairs,
        gaps=comparison.gaps,
        head_to_head_trials=comparison.head_to_head_trials,
        incomplete_trial_tables=comparison.incomplete_trial_tables,
        discarded=list(discarded),
    )


class PlanSummary(BaseModel):
    """Structured plan dispatched by Planner for the current or latest turn."""

    tasks: list[Subtask]
    ae_query: AEQuery | None = None
    recalled_template: ScreeningTemplate | None = None


class CriticIssueSummary(BaseModel):
    """Human-readable issue raised by Critic or ReviewAEEvidence."""

    subtask_id: str
    kind: Literal["missing_result", "unverified_ids"] | AEIssueKind
    ids: list[str]
    detail: str


def summarize_issues(issues: list[CriticIssue]) -> list[CriticIssueSummary]:
    from agent.multi import issue_details

    return [
        CriticIssueSummary(
            subtask_id=issue.subtask_id,
            kind=issue.kind,
            ids=issue.ids,
            detail=detail,
        )
        for issue, detail in zip(issues, issue_details(issues), strict=True)
    ]


class PendingApproval(BaseModel):
    interrupt_id: str
    proposal: ApprovalInterrupt


class ThreadState(ThreadCreated):
    exists: bool
    next_nodes: tuple[str, ...]
    step_count: int
    messages: list[HumanHistory | AIHistory | ToolHistory]
    incomplete_turn: bool | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    pending_approval: PendingApproval | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    plan: PlanSummary | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    ae_comparison: AEComparisonPayload | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    analog_comparisons: list[AnalogComparison] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    issues: list[CriticIssueSummary] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )


class UploadedDataset(BaseModel):
    dataset_id: DatasetId
    filename: str
    row_count: int
    columns: list[str]


class SSEPayload(BaseModel):
    event: ClassVar[str]

    def encode(self) -> str:
        return (
            f"event: {self.event}\ndata: {self.model_dump_json(exclude_unset=True)}\n\n"
        )


class BranchEvent(SSEPayload):
    subtask_id: str | None = Field(default=None, exclude_if=lambda value: value is None)


class Node(BranchEvent):
    event = "node"
    node: str
    recovering: bool = False


class PlanEvent(SSEPayload):
    event = "plan"
    tasks: list[Subtask]
    ae_query: AEQuery | None = None
    recalled_template: ScreeningTemplate | None = None


class CriticEvent(SSEPayload):
    event = "critic"
    node: Literal["Critic", "ReviewAEEvidence"]
    passed: bool
    critique_passes: int
    will_retry: bool
    issues: list[CriticIssueSummary]
    ae_comparison: AEComparisonPayload | None = None


class ToolCallEvent(BranchEvent):
    event = "tool_call"
    tool_name: str
    tool_call_id: str
    args: dict


class InvalidToolCallEvent(BranchEvent):
    event = "tool_call"
    tool_name: str | None
    tool_call_id: str
    raw_args: str | None


class ToolResult(BranchEvent):
    event = "tool_result"
    tool_name: str | None
    tool_call_id: str
    output: str
    status: Literal["success", "error"]
    files: list[ArtifactReference] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )


class Token(SSEPayload):
    event = "token"
    content: str


class RunError(SSEPayload):
    event = "error"
    detail: str


class InterruptEvent(SSEPayload, PendingApproval):
    event = "interrupt"
    thread_id: UUID


class Done(SSEPayload):
    event = "done"
    thread_id: UUID
    final_response: str
