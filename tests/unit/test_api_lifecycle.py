import asyncio
import socket
from contextlib import asynccontextmanager, nullcontext
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
import uvicorn
from fastapi import FastAPI
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore

from agent import llm, mcp_client, persistence
from api import main
from api.serve import APIServer


async def test_lifespan_failure_returns_503_before_closing_pool(
    monkeypatch, fake_chat_model
):
    monkeypatch.setattr(main, "load_environment", lambda: None)
    monkeypatch.setenv("DATABASE_URL", "postgresql://example.invalid/test")
    monkeypatch.setenv("AGENT_GRAPH_MODE", "single")
    monkeypatch.setenv("LLM_BASE_URL", "https://example.invalid")
    monkeypatch.setenv("LLM_API_KEY", "offline-model-key")
    monkeypatch.setenv("LLM_MODEL", "offline-model")
    monkeypatch.setenv("LANGFUSE_TRACING_ENABLED", "false")

    app = FastAPI(lifespan=main.lifespan)
    app.add_api_route("/health", main.health)
    app.include_router(main.router)
    health_during_cleanup = []

    @asynccontextmanager
    async def pool(database_url):
        try:
            yield object()
        finally:
            health_during_cleanup.append((await client.get("/health")).status_code)

    @asynccontextmanager
    async def tools(*, lit_env):
        yield []

    monkeypatch.setattr(persistence, "open_connection_pool", pool)
    monkeypatch.setattr(
        persistence, "setup_checkpointer", AsyncMock(return_value=InMemorySaver())
    )
    monkeypatch.setattr(
        persistence, "setup_store", AsyncMock(return_value=InMemoryStore())
    )
    monkeypatch.setattr(mcp_client, "open_mcp_tools", tools)
    monkeypatch.setattr(
        llm, "create_llm", lambda settings: fake_chat_model(responses=[])
    )

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        with pytest.raises(httpx.RemoteProtocolError, match="MCP disconnected"):
            async with main.lifespan(app):
                assert (await client.get("/health")).status_code == 200
                raise httpx.RemoteProtocolError("MCP disconnected")

        thread_url = f"/api/threads/{uuid4()}"
        assert health_during_cleanup == [503]
        assert (await client.get("/health")).status_code == 503
        assert (await client.post("/api/threads")).status_code == 503
        assert (await client.get(thread_url)).status_code == 503
        run = await client.post(f"{thread_url}/runs", json={"message": "查询"})
        assert run.status_code == 503


@pytest.mark.parametrize("failed", [False, True])
async def test_api_server_stops_after_lifespan_failure_in_process(failed):
    async def finish_after_startup():
        while not server.started:
            await asyncio.sleep(0.01)
        if failed:
            raise httpx.RemoteProtocolError("MCP disconnected")
        server.should_exit = True

    @asynccontextmanager
    async def lifespan(app):
        async with asyncio.TaskGroup() as tasks:
            tasks.create_task(finish_after_startup())
            yield

    server = APIServer(uvicorn.Config(FastAPI(lifespan=lifespan), lifespan="on"))
    server.capture_signals = nullcontext
    with socket.create_server(("127.0.0.1", 0)) as listener:
        async with asyncio.timeout(5):
            await server.serve(sockets=[listener])
    assert server.started
    assert server.lifespan_failed is failed
