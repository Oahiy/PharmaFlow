"""Public request, checkpoint history, upload and SSE payloads."""

from typing import Annotated, ClassVar, Literal
from uuid import UUID

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.messages.tool import InvalidToolCall, ToolCall
from pydantic import AfterValidator, BaseModel, Field

from agent.approvals import ApprovalDecision, ApprovalInterrupt
from mcp_servers.chem.models import DatasetId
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
