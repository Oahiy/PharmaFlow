import asyncio
import socket
from contextlib import asynccontextmanager, nullcontext
from unittest.mock import Mock

import httpx
import pytest
import uvicorn
from langchain_core.messages import ToolMessage
from starlette.middleware import Middleware

from agent.mcp_client import MCP_LIT_MODE, MCP_SERVER, open_mcp_tools
from agent.references import structured_result
from mcp_servers.chem.models import MoleculeProperties, PropertiesResult
from mcp_servers.chem.server import mcp as chem_mcp
from mcp_servers.lit.config import LitSettings
from mcp_servers.lit.http import open_http
from mcp_servers.lit.models import TrialAdverseEventsResult
from mcp_servers.lit.server import create_server
from rag.retrieval import Retriever


class RecordSessions:
    def __init__(self, app, posts):
        self.app = app
        self.posts = posts

    async def __call__(self, scope, receive, send):
        if (
            scope["type"] == "http"
            and scope["method"] == "POST"
            and scope["path"] == "/mcp"
        ):
            self.posts.append(dict(scope["headers"]).get(b"mcp-session-id"))
        await self.app(scope, receive, send)


@asynccontextmanager
async def serve(mcp):
    posts = []
    app = mcp.http_app(
        transport="streamable-http",
        stateless_http=False,
        middleware=[Middleware(RecordSessions, posts=posts)],
    )
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
    server.capture_signals = nullcontext
    with socket.create_server(("127.0.0.1", 0)) as listener:
        port = listener.getsockname()[1]
        task = asyncio.create_task(server.serve(sockets=[listener]))
        try:
            async with asyncio.timeout(10):
                while not server.started:
                    if task.done():
                        await task
                        pytest.fail(f"{mcp.name} stopped during startup")
                    await asyncio.sleep(0.01)
            yield f"http://127.0.0.1:{port}", posts
        finally:
            server.should_exit = True
            await task


async def test_open_mcp_tools_reuses_stateful_http_sessions_and_marks_tools(
    monkeypatch,
):
    lit = create_server(
        client_factory=lambda: open_http(LitSettings(mode="replay")),
        retriever_factory=lambda: nullcontext(Mock(spec=Retriever)),
    )
    async with (
        asyncio.timeout(30),
        serve(chem_mcp) as (chem_url, chem_posts),
        serve(lit) as (lit_url, lit_posts),
        httpx.AsyncClient() as http,
    ):
        for url in (chem_url, lit_url):
            health = await http.get(f"{url}/health")
            assert health.status_code == 200
            assert health.json() == {"status": "ok"}

        monkeypatch.setenv("CHEM_MCP_URL", f"{chem_url}/mcp")
        monkeypatch.setenv("LIT_MCP_URL", f"{lit_url}/mcp")
        async with open_mcp_tools(lit_env={"LIT_MCP_MODE": "replay"}) as tools:
            by_name = {tool.name: tool for tool in tools}
            compute = by_name["compute_properties"]
            events = by_name["get_trial_adverse_events"]
            assert all(tool.metadata[MCP_SERVER] in {"chem", "lit"} for tool in tools)
            assert compute.metadata[MCP_SERVER] == "chem"
            assert MCP_LIT_MODE not in compute.metadata
            assert events.metadata[MCP_SERVER] == "lit"
            assert events.metadata[MCP_LIT_MODE] == "replay"
            args = {"request": {"nct_id": "NCT04303780", "category": "serious"}}
            for index in range(2):
                computed: ToolMessage = await compute.ainvoke(
                    {
                        "name": compute.name,
                        "type": "tool_call",
                        "id": f"chem-{index}",
                        "args": {"request": {"smiles": ["CCO"]}},
                    }
                )
                trial: ToolMessage = await events.ainvoke(
                    {
                        "name": events.name,
                        "type": "tool_call",
                        "id": f"lit-{index}",
                        "args": args,
                    }
                )
                assert computed.status == trial.status == "success"
                (molecule,) = PropertiesResult.model_validate(
                    structured_result(computed)
                ).results
                assert isinstance(molecule, MoleculeProperties)
                assert molecule.mw == pytest.approx(46.069)
                assert (
                    TrialAdverseEventsResult.model_validate(
                        structured_result(trial)
                    ).nct_id
                    == "NCT04303780"
                )

    for posts in (chem_posts, lit_posts):
        initialization, *session_ids = posts
        assert initialization is None
        assert len(session_ids) >= 4
        assert len(set(session_ids)) == 1 and session_ids[0] is not None
