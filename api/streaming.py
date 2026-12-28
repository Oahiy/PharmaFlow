"""Translate a single graph run's v2 callback stream to SSE frames."""

import json
import logging
from collections import defaultdict
from collections.abc import AsyncGenerator, Awaitable, Callable, Iterator
from contextlib import aclosing
from typing import TYPE_CHECKING
from uuid import UUID

from fastapi.responses import StreamingResponse
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.runnables.schema import StreamEvent
from langgraph.store.base import BaseStore
from starlette.types import Receive, Scope, Send

from agent.approvals import ApprovalInterrupt
from sandbox.tool import sandbox_worker_scope

from .schemas import (
    CriticEvent,
    Done,
    InterruptEvent,
    InvalidToolCallEvent,
    Node,
    PendingApproval,
    PlanEvent,
    ResumeRequest,
    RunError,
    RunRequest,
    Token,
    ToolCallEvent,
    ToolResult,
    build_ae_comparison_payload,
    summarize_issues,
    tool_artifacts,
)
from .workbench import ThreadStatus, touch_thread_record

if TYPE_CHECKING:
    from langgraph.graph.state import CompiledStateGraph
    from langgraph.types import StateSnapshot

    from agent.state import TurnInput

logger = logging.getLogger(__name__)
type TurnTracer = Callable[[UUID], RunnableConfig]
type OnCloseCallback = Callable[[], Awaitable[None]]


class RunResponse(StreamingResponse):
    media_type = "text/event-stream"

    def __init__(
        self,
        frames: AsyncGenerator[str, None],
        *,
        on_close: OnCloseCallback | None = None,
    ):
        self.frames = frames
        self._on_close = on_close
        super().__init__(
            frames, headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        # A disconnect during send() leaves the generator suspended at yield.
        # Stop the graph before the request-scoped database lock is released.
        try:
            async with sandbox_worker_scope(), aclosing(self.frames):
                await super().__call__(scope, receive, send)
        finally:
            if self._on_close is not None:
                await self._on_close()


def is_graph_node(event: StreamEvent, subgraphs: set[str]) -> bool:
    # Exclude child chains, including the internal ToolNode also named "tools".
    parents = event["parent_ids"]
    return (
        len(parents) == 1 or (bool(parents) and parents[-1] in subgraphs)
    ) and event.get("metadata", {}).get("langgraph_node") == event["name"]


def node_tool_results(output: dict | list, key: str) -> Iterator[ToolMessage]:
    from langgraph.types import Command

    # ToolNode returns a list of state updates when a tool returns a Command.
    for update in output if isinstance(output, list) else [output]:
        values = update.update if isinstance(update, Command) else update
        if isinstance(values, dict) and key in values:
            yield from (m for m in values[key] if isinstance(m, ToolMessage))


def tool_result(
    message: ToolMessage, name: str | None, subtask_id: str | None
) -> ToolResult:
    content = message.content
    return ToolResult(
        subtask_id=subtask_id,
        tool_name=name,
        tool_call_id=message.tool_call_id,
        status=message.status,
        files=tool_artifacts(message),
        output=content
        if isinstance(content, str)
        else json.dumps(content, ensure_ascii=False),
    )


def tool_calls(reply: AIMessage, subtask_id: str | None) -> Iterator[str]:
    for call in reply.tool_calls:
        yield ToolCallEvent(
            subtask_id=subtask_id,
            tool_name=call["name"],
            tool_call_id=call["id"],
            args=call["args"],
        ).encode()
    for invalid in reply.invalid_tool_calls:
        yield InvalidToolCallEvent(
            subtask_id=subtask_id,
            tool_name=invalid["name"],
            tool_call_id=invalid["id"],
            raw_args=invalid["args"],
        ).encode()


def node_frame(
    event: StreamEvent, subgraphs: set[str], *, recovering: bool
) -> str | None:
    from agent.multi import WORKER_NODES

    name = event["name"]
    if name in {f"{node}ReAct" for node in WORKER_NODES.values()}:
        subgraphs.add(event["run_id"])
    if not is_graph_node(event, subgraphs):
        return None
    subtask_id = event["metadata"].get("subtask_id")
    if name in WORKER_NODES.values():
        subtask_id = event["data"]["input"]["subtask"].id
    details = {"recovering": True} if recovering else {}
    return Node(node=name, subtask_id=subtask_id, **details).encode()


def plan_frame(output: dict) -> str:
    return PlanEvent(
        tasks=output["tasks"],
        ae_query=output.get("ae_query"),
        recalled_template=output.get("recalled_template"),
    ).encode()


def critic_frame(node: str, output: dict) -> str:
    from agent.graph import MAX_CRITIC_RETURNS

    issues = output["issues"]
    passes = output["critique_passes"]
    comparison = output.get("ae_comparison")
    assert node in {"Critic", "ReviewAEEvidence"}
    return CriticEvent(
        node=node,
        passed=not issues,
        critique_passes=passes,
        will_retry=bool(issues) and passes <= MAX_CRITIC_RETURNS,
        issues=summarize_issues(issues),
        ae_comparison=None
        if comparison is None
        else build_ae_comparison_payload(comparison),
    ).encode()


def pending_approval(snapshot: "StateSnapshot") -> PendingApproval | None:
    if not snapshot.interrupts:
        return None
    (pending,) = snapshot.interrupts
    return PendingApproval(
        interrupt_id=pending.id,
        proposal=ApprovalInterrupt.model_validate(pending.value),
    )


def interrupt_frame(thread_id: UUID, approval: PendingApproval) -> str:
    return InterruptEvent(
        thread_id=thread_id,
        interrupt_id=approval.interrupt_id,
        proposal=approval.proposal,
    ).encode()


async def _set_status(
    store: BaseStore | None,
    user_id: str,
    thread_id: UUID,
    status: ThreadStatus,
    *,
    message: str | None = None,
    dataset_id: str | None = None,
) -> None:
    if store is None:
        return
    await touch_thread_record(
        store,
        user_id,
        thread_id,
        status=status,
        message=message,
        dataset_id=dataset_id,
    )


async def stream_run(
    graph: "CompiledStateGraph",
    thread_id: UUID,
    request: RunRequest | ResumeRequest,
    *,
    trace_for_thread: TurnTracer | None,
    snapshot: "StateSnapshot | None" = None,
    store: BaseStore | None = None,
    state_tracker: dict[str, bool] | None = None,
) -> AsyncGenerator[str, None]:
    from langgraph.types import Command

    from agent.graph import is_multi_graph, resume_config, turn_recursion_limit
    from agent.multi import CRITIC, PLANNER, REVIEW_AE

    multi = is_multi_graph(graph)
    thread_config: RunnableConfig = {
        "configurable": {"thread_id": str(thread_id), "user_id": request.user_id},
    }

    async def mark_final(status: ThreadStatus) -> None:
        await _set_status(store, request.user_id, thread_id, status)
        if state_tracker is not None:
            state_tracker["finalized"] = True

    try:
        if isinstance(request, RunRequest):
            await _set_status(
                store,
                request.user_id,
                thread_id,
                "running",
                message=request.message,
                dataset_id=request.dataset_id,
            )
        else:
            await _set_status(store, request.user_id, thread_id, "running")

        if snapshot is None:
            snapshot = await graph.aget_state(thread_config)
        turn: TurnInput | Command
        if isinstance(request, ResumeRequest):
            (pending,) = snapshot.interrupts
            turn = Command(resume={pending.id: request.decision})
            config = await resume_config(graph, thread_config, snapshot)
        else:
            message = request.message
            if request.dataset_id is not None:
                message += f"\n\n本轮候选分子数据集 dataset_id：{request.dataset_id}"
            turn = {
                "messages": [HumanMessage(content=message)],
                "step_count": 0,
                "max_steps": request.max_steps,
            }
            config = {
                **thread_config,
                "recursion_limit": turn_recursion_limit(graph, request.max_steps),
            }

        if isinstance(request, RunRequest) and snapshot.next:
            approval = pending_approval(snapshot)
            if approval is not None:
                await mark_final("awaiting_approval")
                yield interrupt_frame(thread_id, approval)
                return
            # The recovered reply belongs to the previous user message.
            recovery_config = await resume_config(graph, thread_config, snapshot)
            if trace_for_thread is not None:
                recovery_config.update(trace_for_thread(thread_id))
            recovery = graph.astream_events(
                None,
                recovery_config,
                version="v2",
                include_types=["chain"],
            )
            recovery_subgraphs: set[str] = set()
            async with aclosing(recovery):
                async for event in recovery:
                    if event["event"] == "on_chain_start":
                        frame = node_frame(event, recovery_subgraphs, recovering=True)
                        if frame is not None:
                            yield frame
            approval = pending_approval(await graph.aget_state(thread_config))
            if approval is not None:
                await mark_final("awaiting_approval")
                yield interrupt_frame(thread_id, approval)
                return

        emitted_results: dict[tuple[str | None, int], set[str]] = defaultdict(set)
        subgraphs: set[str] = set()
        if trace_for_thread is not None:
            config.update(trace_for_thread(thread_id))
        events = graph.astream_events(turn, config, version="v2", stream_mode="values")
        async with aclosing(events):
            async for event in events:
                kind, name, data = event["event"], event["name"], event["data"]
                metadata = event.get("metadata", {})
                model_role = metadata.get("pharmaflow_model_role")
                subtask_id = metadata.get("subtask_id")
                scope = (subtask_id, metadata.get("subtask_attempt", 0))
                if kind == "on_chain_start":
                    frame = node_frame(event, subgraphs, recovering=False)
                    if frame is not None:
                        yield frame
                elif kind == "on_chat_model_stream":
                    if model_role == ("reporter" if multi else "agent"):
                        content = data["chunk"].text
                        if content:
                            yield Token(content=content).encode()
                elif (
                    kind == "on_chat_model_end" and not multi and model_role == "agent"
                ):
                    emitted_results[scope].clear()
                    for frame in tool_calls(data["output"], subtask_id):
                        yield frame
                elif kind == "on_tool_end" and isinstance(data["output"], ToolMessage):
                    result = data["output"]
                    if result.tool_call_id not in emitted_results[scope]:
                        emitted_results[scope].add(result.tool_call_id)
                        yield tool_result(result, name, subtask_id).encode()
                elif kind == "on_chain_end" and is_graph_node(event, subgraphs):
                    output = data["output"]
                    if multi and name == PLANNER and isinstance(output, dict):
                        yield plan_frame(output)
                    elif (
                        multi
                        and name in {CRITIC, REVIEW_AE}
                        and isinstance(output, dict)
                    ):
                        yield critic_frame(name, output)
                    key = "worker_messages" if multi else "messages"
                    if multi and name == "react":
                        emitted_results[scope].clear()
                        for frame in tool_calls(output[key][0], subtask_id):
                            yield frame
                    for result in node_tool_results(output, key):
                        if result.tool_call_id not in emitted_results[scope]:
                            emitted_results[scope].add(result.tool_call_id)
                            yield tool_result(result, result.name, subtask_id).encode()
        latest = await graph.aget_state(thread_config)
        approval = pending_approval(latest)
        if approval is not None:
            await mark_final("awaiting_approval")
            yield interrupt_frame(thread_id, approval)
        else:
            if latest.next:
                raise RuntimeError(f"会话流结束时仍有待执行节点：{latest.next!r}")
            last_message = latest.values["messages"][-1]
            await mark_final("idle")
            yield Done(thread_id=thread_id, final_response=last_message.text).encode()
    except Exception as exc:
        logger.exception("会话 %s 运行失败", thread_id)
        try:
            await mark_final("error")
        except Exception:
            logger.exception("更新会话 %s 错误状态失败", thread_id)
        yield RunError(detail=f"{type(exc).__name__}: {exc}").encode()
