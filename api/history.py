"""Build a display history from the completed parent checkpoints."""

from collections.abc import Iterator
from contextlib import aclosing
from dataclasses import dataclass

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langgraph.graph import START
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import StateSnapshot

from agent.approvals import AnalogComparison
from agent.evidence.models import AEComparison, DiscardedExtraction
from agent.graph import requests_tools, unstarted_turn
from agent.state import (
    ChatMessage,
    MultiState,
    WorkerState,
    ordered_results,
    results_by_task,
)


@dataclass(frozen=True)
class MultiThreadHistory:
    """Reconstructed display messages plus latest structured inspector state."""

    messages: list[ChatMessage]
    incomplete: bool
    step_count: int
    latest_ae: tuple[AEComparison, list[DiscardedExtraction]] | None
    analog_comparisons: list[AnalogComparison]


def _worker_tools(
    state: MultiState, pending: WorkerState | None = None
) -> Iterator[ChatMessage]:
    results = results_by_task(state)
    for subtask in state["tasks"]:
        if pending is not None and pending["subtask"].id == subtask.id:
            messages = pending["worker_messages"]
        elif subtask.id in results:
            messages = results[subtask.id].messages
        else:
            continue
        for message in messages:
            if isinstance(message, ToolMessage) or requests_tools(message):
                yield message


def _extract_ae(
    values: MultiState,
) -> tuple[AEComparison, list[DiscardedExtraction]] | None:
    raw = values.get("ae_comparison")
    if raw is None:
        return None
    discarded = [
        item
        for result in values.get("evidence_results", ())
        if result.extraction is not None
        for item in result.extraction.discarded
    ]
    joined = values.get("ae_joined_extraction")
    if joined is not None:
        discarded.extend(joined.discarded)
    return raw, discarded


def _extract_analogs(values: MultiState) -> list[AnalogComparison]:
    if "tasks" not in values:
        return []
    return [
        result.analog_comparison
        for result in ordered_results(values)
        if result.analog_comparison is not None
    ]


def _completed_report(snapshot: StateSnapshot) -> str | None:
    if not snapshot.next and "turn_id" in snapshot.values:
        last = snapshot.values["messages"][-1]
        if isinstance(last, AIMessage) and not requests_tools(last):
            return last.id
    return None


async def multi_history(
    graph: CompiledStateGraph,
    thread_config: RunnableConfig,
    latest: StateSnapshot,
) -> MultiThreadHistory:
    messages: list[ChatMessage] = list(latest.values.get("messages", []))
    if latest.next == (START,):
        messages.extend((await unstarted_turn(graph, latest))["messages"])

    reports = {
        message.id
        for message in messages
        if isinstance(message, AIMessage) and not requests_tools(message)
    }
    records: dict[str, list[ChatMessage]] = {}
    analogs_by_report: dict[str, list[AnalogComparison]] = {}
    latest_ae = _extract_ae(latest.values)
    current = _completed_report(latest)
    if current is not None:
        records[current] = list(_worker_tools(latest.values))
        analogs_by_report[current] = _extract_analogs(latest.values)
        reports.remove(current)
    if reports:
        older = graph.aget_state_history(thread_config, before=latest.config)
        async with aclosing(older):
            async for snapshot in older:
                report = _completed_report(snapshot)
                if report is not None and report in reports:
                    records[report] = list(_worker_tools(snapshot.values))
                    analogs_by_report[report] = _extract_analogs(snapshot.values)
                    if latest_ae is None:
                        latest_ae = _extract_ae(snapshot.values)
                    reports.remove(report)
                    if not reports:
                        break

    history: list[ChatMessage] = []
    analog_comparisons: list[AnalogComparison] = []
    for message in messages:
        if isinstance(message, AIMessage) and message.id in records:
            history.extend(records[message.id])
            analog_comparisons.extend(analogs_by_report[message.id])
        history.append(message)

    last = messages[-1]
    incomplete = isinstance(last, HumanMessage)
    if incomplete and (last.id is None or last.id != latest.values.get("turn_id")):
        return MultiThreadHistory(
            messages=history,
            incomplete=True,
            step_count=0,
            latest_ae=latest_ae,
            analog_comparisons=analog_comparisons,
        )
    step_count = latest.values["step_count"]
    if incomplete:
        pending = None
        if latest.interrupts:
            (task,) = (task for task in latest.tasks if task.interrupts)
            assert isinstance(task.state, StateSnapshot)
            pending = task.state.values
            step_count += pending["worker_steps"]
        history.extend(_worker_tools(latest.values, pending))
        analog_comparisons.extend(_extract_analogs(latest.values))
    return MultiThreadHistory(
        messages=history,
        incomplete=incomplete,
        step_count=step_count,
        latest_ae=latest_ae,
        analog_comparisons=analog_comparisons,
    )
