"""FastAPI entry point for persistent PharmaFlow chat."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import partial
from typing import TYPE_CHECKING, Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from langgraph.constants import START
from psycopg import AsyncConnection
from starlette.concurrency import run_in_threadpool

from agent.config import AgentSettings, api_revision, load_environment
from sandbox.artifacts import find_artifact

from .schemas import (
    ResumeRequest,
    RunRequest,
    ThreadCreated,
    ThreadState,
    UploadedDataset,
    serialize_message,
)
from .streaming import RunResponse, TurnTracer, pending_approval, stream_run
from .uploads import UploadSettings, receive_upload, save_upload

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


def get_upload_settings(request: Request) -> UploadSettings:
    return request.app.state.upload_settings


def get_turn_tracer(request: Request) -> TurnTracer | None:
    return request.app.state.trace_for_thread


GraphDependency = Annotated["CompiledStateGraph", Depends(get_agent_graph)]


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


@app.get("/health", responses={503: {"description": "分析服务暂不可用"}})
async def health(_graph: GraphDependency) -> dict[str, str]:
    return {"status": "ok"}


@router.post("/threads", dependencies=[Depends(get_agent_graph)])
async def create_thread() -> ThreadCreated:
    return ThreadCreated(thread_id=uuid4())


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
    return RunResponse(
        stream_run(
            graph,
            thread_id,
            request,
            trace_for_thread=trace_for_thread,
            snapshot=snapshot,
        )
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
    return RunResponse(
        stream_run(
            graph,
            thread_id,
            request,
            trace_for_thread=trace_for_thread,
            snapshot=snapshot,
        )
    )


@router.get("/threads/{thread_id}")
async def get_thread(thread_id: UUID, graph: GraphDependency) -> ThreadState:
    from agent.graph import is_multi_graph

    from .history import multi_history

    config = {"configurable": {"thread_id": str(thread_id)}}
    snapshot = await graph.aget_state(config, subgraphs=True)
    if snapshot.created_at is None:
        return ThreadState(
            thread_id=thread_id, exists=False, next_nodes=(), step_count=0, messages=[]
        )
    if is_multi_graph(graph):
        messages, incomplete, step_count = await multi_history(graph, config, snapshot)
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


app.include_router(router)
