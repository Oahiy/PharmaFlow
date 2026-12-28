"""FastAPI entry point for persistent PharmaFlow chat and workbench APIs."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import partial
from typing import TYPE_CHECKING, Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Body, Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.constants import START
from langgraph.store.base import BaseStore
from psycopg import AsyncConnection
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from agent.config import AgentSettings, api_revision, load_environment
from mcp_servers.chem.models import DatasetId
from sandbox.artifacts import find_artifact

from .datasets import (
    DatasetListResponse,
    DatasetPreview,
    dataset_file_path,
    list_datasets,
    preview_dataset,
)
from .molecules import (
    BatchSvgRequest,
    BatchSvgResponse,
    MoleculePreview,
    MoleculePreviewRequest,
    preview_molecule,
    render_batch_svg,
)
from .schemas import (
    PlanSummary,
    ResumeRequest,
    RunRequest,
    ThreadCreated,
    ThreadState,
    UploadedDataset,
    UserId,
    build_ae_comparison_payload,
    serialize_message,
    summarize_issues,
)
from .streaming import RunResponse, TurnTracer, pending_approval, stream_run
from .uploads import UploadSettings, receive_upload, save_upload
from .workbench import (
    CreateThreadRequest,
    TemplateListResponse,
    TemplateRecord,
    TemplateUpsertRequest,
    ThreadListResponse,
    ThreadSummary,
    UpdateThreadRequest,
    create_thread_record,
    delete_template,
    delete_thread_record,
    list_templates,
    list_threads,
    rename_thread_record,
    touch_thread_record,
    upsert_template,
)

if TYPE_CHECKING:
    from langgraph.graph.state import CompiledStateGraph


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # Strict checkpoint deserialization is configured at LangGraph import time.
    load_environment()
    from agent.graph import build_graph
    from agent.llm import create_extraction_llm, create_llm, create_summary_llm
    from agent.mcp_client import lit_env_from_process, open_mcp_tools
    from agent.persistence import open_connection_pool, setup_checkpointer, setup_store
    from agent.skills import load_skills
    from agent.tracing import langfuse_turn_trace, open_langfuse
    from sandbox.tool import create_run_python_tool

    skills = load_skills()
    async with open_langfuse(required=False) as langfuse:
        app.state.trace_for_thread = None
        if langfuse is not None:
            tags = [f"api-{app.version}"]
            revision = await run_in_threadpool(api_revision)
            if revision is not None:
                tags.append(revision)
            app.state.trace_for_thread = partial(langfuse_turn_trace, tags=tags)
        settings = AgentSettings.from_env()
        app.state.database_url = settings.database_url
        app.state.upload_settings = UploadSettings.from_env()
        async with open_connection_pool(
            settings.database_url.get_secret_value()
        ) as pool:
            checkpointer = await setup_checkpointer(pool)
            store = await setup_store(pool)
            async with open_mcp_tools(lit_env=lit_env_from_process()) as tools:
                app.state.graph = build_graph(
                    create_llm(settings.llm),
                    [*tools, create_run_python_tool()],
                    checkpointer,
                    settings=settings.graph,
                    summary_model=create_summary_llm(settings),
                    extraction_model=create_extraction_llm(settings),
                    skills=skills,
                    store=store,
                )
                try:
                    yield
                finally:
                    app.state.graph = None


app = FastAPI(title="PharmaFlow Agent", lifespan=lifespan)
app.state.graph = None
router = APIRouter(prefix="/api")


async def get_agent_graph(request: Request) -> "CompiledStateGraph":
    graph: CompiledStateGraph | None = request.app.state.graph
    if graph is None:
        raise HTTPException(503, "分析服务暂不可用。")
    return graph


GraphDependency = Annotated["CompiledStateGraph", Depends(get_agent_graph)]


async def get_store(graph: GraphDependency) -> BaseStore:
    if graph.store is None:
        raise HTTPException(503, "持久化存储服务暂不可用。")
    return graph.store


StoreDependency = Annotated[BaseStore, Depends(get_store)]


def get_upload_settings(request: Request) -> UploadSettings:
    return request.app.state.upload_settings


def get_turn_tracer(request: Request) -> TurnTracer | None:
    return request.app.state.trace_for_thread


async def claim_thread(
    thread_id: UUID, request: Request, _graph: GraphDependency
) -> AsyncIterator[None]:
    # This session owns the lock until the SSE response closes. Keep it separate
    # from the checkpoint pool so active runs cannot exhaust their own writers.
    async with await AsyncConnection.connect(
        request.app.state.database_url.get_secret_value(), autocommit=True
    ) as conn:
        cursor = await conn.execute(
            "SELECT pg_try_advisory_lock(hashtextextended(%s, 0))", (str(thread_id),)
        )
        row = await cursor.fetchone()
        assert row is not None
        if not row[0]:
            raise HTTPException(409, "此会话正在运行，请等待当前运行结束后再发送。")
        yield


def _build_close_handler(
    graph: "CompiledStateGraph",
    thread_id: UUID,
    user_id: str,
    state_tracker: dict[str, bool],
):
    store = graph.store
    if store is None:
        return None

    async def on_close() -> None:
        if state_tracker["finalized"]:
            return
        snapshot = await graph.aget_state(
            {"configurable": {"thread_id": str(thread_id)}}
        )
        status = "awaiting_approval" if snapshot.interrupts else "idle"
        await touch_thread_record(store, user_id, thread_id, status=status)

    return on_close


@app.get("/health", responses={503: {"description": "分析服务暂不可用"}})
async def health(_graph: GraphDependency) -> dict[str, str]:
    return {"status": "ok"}


@router.get("/threads")
async def get_threads(
    store: StoreDependency,
    user_id: Annotated[UserId, Query()] = "default",
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> ThreadListResponse:
    return await list_threads(store, user_id, limit=limit)


@router.post("/threads")
async def create_thread(
    graph: GraphDependency,
    request: Annotated[CreateThreadRequest | None, Body()] = None,
) -> ThreadCreated:
    thread_id = uuid4()
    if graph.store is not None:
        user_id = "default" if request is None else request.user_id
        title = None if request is None else request.title
        await create_thread_record(graph.store, user_id, thread_id, title=title)
    return ThreadCreated(thread_id=thread_id)


@router.patch(
    "/threads/{thread_id}",
    responses={404: {"description": "会话不存在"}},
)
async def update_thread(
    thread_id: UUID,
    request: UpdateThreadRequest,
    store: StoreDependency,
) -> ThreadSummary:
    updated = await rename_thread_record(
        store, request.user_id, thread_id, request.title
    )
    if updated is None:
        raise HTTPException(404, "此会话不存在。")
    return updated


@router.delete(
    "/threads/{thread_id}",
    status_code=204,
    responses={
        404: {"description": "会话不存在"},
        409: {"description": "会话正在运行"},
    },
    dependencies=[Depends(claim_thread, scope="request")],
)
async def remove_thread(
    thread_id: UUID,
    graph: GraphDependency,
    store: StoreDependency,
    user_id: Annotated[UserId, Query()] = "default",
) -> None:
    checkpointer = (
        graph.checkpointer
        if isinstance(graph.checkpointer, BaseCheckpointSaver)
        else None
    )
    deleted = await delete_thread_record(
        store, user_id, thread_id, checkpointer=checkpointer
    )
    if not deleted:
        raise HTTPException(404, "此会话不存在。")


@router.post(
    "/threads/{thread_id}/runs",
    response_class=RunResponse,
    status_code=200,
    responses={409: {"description": "会话正在运行或等待审批"}},
    dependencies=[Depends(claim_thread, scope="request")],
)
async def run_thread(
    thread_id: UUID,
    request: RunRequest,
    graph: GraphDependency,
    trace_for_thread: Annotated[TurnTracer | None, Depends(get_turn_tracer)],
) -> RunResponse:
    snapshot = await graph.aget_state({"configurable": {"thread_id": str(thread_id)}})
    if snapshot.interrupts:
        raise HTTPException(409, "请先完成待处理的分子改造审批。")
    tracker = {"finalized": False}
    return RunResponse(
        stream_run(
            graph,
            thread_id,
            request,
            trace_for_thread=trace_for_thread,
            snapshot=snapshot,
            store=graph.store,
            state_tracker=tracker,
        ),
        on_close=_build_close_handler(graph, thread_id, request.user_id, tracker),
    )


@router.post(
    "/threads/{thread_id}/resume",
    response_class=RunResponse,
    status_code=200,
    responses={
        404: {"description": "会话不存在"},
        409: {"description": "会话正在运行或没有可提交的审批"},
    },
    dependencies=[Depends(claim_thread, scope="request")],
)
async def resume_thread(
    thread_id: UUID,
    request: ResumeRequest,
    graph: GraphDependency,
    trace_for_thread: Annotated[TurnTracer | None, Depends(get_turn_tracer)],
) -> RunResponse:
    snapshot = await graph.aget_state({"configurable": {"thread_id": str(thread_id)}})
    if snapshot.created_at is None:
        raise HTTPException(404, "此会话不存在。")
    if not snapshot.interrupts:
        raise HTTPException(409, "此会话没有待处理的分子改造审批。")
    user_id = snapshot.values.get("template_user_id")
    if user_id is not None and user_id != request.user_id:
        raise HTTPException(409, "请使用发起本轮分析时的用户 ID 提交审批。")
    tracker = {"finalized": False}
    return RunResponse(
        stream_run(
            graph,
            thread_id,
            request,
            trace_for_thread=trace_for_thread,
            snapshot=snapshot,
            store=graph.store,
            state_tracker=tracker,
        ),
        on_close=_build_close_handler(graph, thread_id, request.user_id, tracker),
    )


@router.get("/threads/{thread_id}")
async def get_thread(thread_id: UUID, graph: GraphDependency) -> ThreadState:
    from agent.graph import is_multi_graph
    from agent.state import ordered_results

    from .history import multi_history

    config = {"configurable": {"thread_id": str(thread_id)}}
    snapshot = await graph.aget_state(config, subgraphs=True)
    if snapshot.created_at is None:
        return ThreadState(
            thread_id=thread_id, exists=False, next_nodes=(), step_count=0, messages=[]
        )
    plan = None
    ae_comparison = None
    analog_comparisons = None
    issues = None
    if is_multi_graph(graph):
        messages, incomplete, step_count = await multi_history(graph, config, snapshot)
        values = snapshot.values
        if "tasks" in values:
            plan = PlanSummary(
                tasks=values["tasks"],
                ae_query=values.get("ae_query"),
                recalled_template=values.get("recalled_template"),
            )
            comparisons = [
                result.analog_comparison
                for result in ordered_results(values)
                if result.analog_comparison is not None
            ]
            if comparisons:
                analog_comparisons = comparisons
        raw_comparison = values.get("ae_comparison")
        if raw_comparison is not None:
            discarded = [
                item
                for result in values["evidence_results"]
                if result.extraction is not None
                for item in result.extraction.discarded
            ]
            joined = values.get("ae_joined_extraction")
            if joined is not None:
                discarded.extend(joined.discarded)
            ae_comparison = build_ae_comparison_payload(raw_comparison, discarded)
        raw_issues = values.get("issues")
        if raw_issues:
            issues = summarize_issues(raw_issues)
    else:
        messages = snapshot.values["messages"]
        incomplete = None
        # The initial input checkpoint precedes the first write to step_count.
        step_count = 0 if snapshot.next == (START,) else snapshot.values["step_count"]
    return ThreadState(
        thread_id=thread_id,
        exists=True,
        next_nodes=snapshot.next,
        step_count=step_count,
        messages=[serialize_message(message) for message in messages],
        incomplete_turn=incomplete,
        pending_approval=pending_approval(snapshot),
        plan=plan,
        ae_comparison=ae_comparison,
        analog_comparisons=analog_comparisons,
        issues=issues,
    )


@router.get("/threads/{thread_id}/artifacts/{artifact_id}", response_class=FileResponse)
def get_artifact(thread_id: UUID, artifact_id: UUID) -> FileResponse:
    path = find_artifact(thread_id, artifact_id)
    if path is None:
        raise HTTPException(404, "此会话没有该图表。")
    return FileResponse(
        path,
        media_type="image/png",
        headers={"X-Content-Type-Options": "nosniff"},
    )


@router.get("/users/{user_id}/templates")
async def get_user_templates(
    user_id: UserId, store: StoreDependency
) -> TemplateListResponse:
    return await list_templates(store, user_id)


@router.put(
    "/users/{user_id}/templates/{target}",
    responses={422: {"description": "靶点名称或筛选阈值无效"}},
)
async def put_user_template(
    user_id: UserId,
    target: str,
    request: TemplateUpsertRequest,
    store: StoreDependency,
) -> TemplateRecord:
    try:
        return await upsert_template(store, user_id, target, request)
    except ValidationError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.delete(
    "/users/{user_id}/templates/{target}",
    status_code=204,
    responses={404: {"description": "筛选模板不存在"}},
)
async def remove_user_template(
    user_id: UserId, target: str, store: StoreDependency
) -> None:
    try:
        deleted = await delete_template(store, user_id, target)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if not deleted:
        raise HTTPException(404, "此靶点筛选模板不存在。")


@router.get("/datasets")
async def get_datasets(
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> DatasetListResponse:
    return await run_in_threadpool(list_datasets, limit=limit)


@router.get(
    "/datasets/{dataset_id}/preview",
    responses={404: {"description": "数据集不存在"}},
)
async def get_dataset_preview(
    dataset_id: DatasetId,
    limit: Annotated[int, Query(ge=1, le=200)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> DatasetPreview:
    try:
        return await run_in_threadpool(
            preview_dataset, dataset_id, limit=limit, offset=offset
        )
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get(
    "/datasets/{dataset_id}/download",
    response_class=FileResponse,
    responses={404: {"description": "数据集不存在"}},
)
async def download_dataset(dataset_id: DatasetId) -> FileResponse:
    try:
        path = await run_in_threadpool(dataset_file_path, dataset_id)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    return FileResponse(
        path,
        media_type="text/csv; charset=utf-8",
        filename=f"{dataset_id}.csv",
        headers={"X-Content-Type-Options": "nosniff"},
    )


@router.post(
    "/datasets/upload",
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["file"],
                        "properties": {"file": {"type": "string", "format": "binary"}},
                    }
                }
            },
        }
    },
)
async def upload_dataset(
    request: Request, settings: Annotated[UploadSettings, Depends(get_upload_settings)]
) -> UploadedDataset:
    async with receive_upload(request, settings.max_bytes) as file:
        return await run_in_threadpool(save_upload, file, settings)


@router.post("/molecules/preview")
async def preview_molecule_endpoint(
    request: MoleculePreviewRequest,
) -> MoleculePreview:
    return await run_in_threadpool(preview_molecule, request)


@router.post("/molecules/batch-svg")
async def batch_svg_endpoint(request: BatchSvgRequest) -> BatchSvgResponse:
    return await run_in_threadpool(render_batch_svg, request)


app.include_router(router)
