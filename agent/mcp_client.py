"""Keep both MCP sessions open for the lifetime of the agent."""

import asyncio
import logging
import os
import sys
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager

from langchain_core.tools import BaseTool
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_mcp_adapters.sessions import Connection
from langchain_mcp_adapters.tools import load_mcp_tools
from mcp import ClientSession, McpError

from mcp_servers.chem.datasets import derived_directory, upload_directory
from mcp_servers.lit.config import DEFAULT_LIT_MODE

from .config import PROJECT_ROOT, MCPSettings

MCP_SERVER = "mcp_server"
MCP_LIT_MODE = "lit_mcp_mode"
_HTTP_PING_INTERVAL_SECONDS = 5
_HTTP_PING_TIMEOUT_SECONDS = 10
_HTTP_PING_MAX_FAILURES = 3
logger = logging.getLogger(__name__)


def lit_env_from_process() -> dict[str, str]:
    return {
        name: os.environ[name]
        for name in (
            "LIT_MCP_MODE",
            "LIT_MCP_RECORDINGS_DIR",
            "NCBI_API_KEY",
            "QDRANT_URL",
            "FASTEMBED_CACHE_PATH",
            "RAG_CHUNKS_PATH",
        )
        if name in os.environ
    }


def _stdio_connections(lit_env: Mapping[str, str]) -> dict[str, Connection]:
    stdio_env = {
        "PATH": os.pathsep.join(os.get_exec_path()),
        "PYTHONPATH": str(PROJECT_ROOT),
        "FASTMCP_ENV_FILE": os.devnull,
    }
    return {
        "chem": {
            "transport": "stdio",
            "command": sys.executable,
            "args": ["-m", "mcp_servers.chem.server"],
            "cwd": str(PROJECT_ROOT),
            "env": {
                **stdio_env,
                "UPLOAD_DIR": str(upload_directory()),
                "DERIVED_DIR": str(derived_directory()),
            },
        },
        "lit": {
            "transport": "stdio",
            "command": sys.executable,
            "args": ["-m", "mcp_servers.lit.server"],
            "cwd": str(PROJECT_ROOT),
            "env": {**stdio_env, **lit_env},
        },
    }


async def _watch_http_session(server: str, session: ClientSession) -> None:
    consecutive_failures = 0
    while True:
        await asyncio.sleep(_HTTP_PING_INTERVAL_SECONDS)
        try:
            async with asyncio.timeout(_HTTP_PING_TIMEOUT_SECONDS):
                await session.send_ping()
        except (McpError, TimeoutError) as exc:
            consecutive_failures += 1
            if consecutive_failures >= _HTTP_PING_MAX_FAILURES:
                raise RuntimeError(
                    f"{server}-mcp 会话探活失败（连续 {consecutive_failures} 次）：{exc!r}"
                ) from exc
            logger.warning(
                "%s-mcp 会话探活失败（第 %d/%d 次），稍后重试：%r",
                server,
                consecutive_failures,
                _HTTP_PING_MAX_FAILURES,
                exc,
            )
        else:
            consecutive_failures = 0


@asynccontextmanager
async def open_mcp_tools(
    *, lit_env: Mapping[str, str], force_stdio: bool = False
) -> AsyncIterator[list[BaseTool]]:
    settings = MCPSettings() if force_stdio else MCPSettings.from_env()
    if settings.chem_url is None:
        connections = _stdio_connections(lit_env)
    else:
        assert settings.lit_url is not None
        connections = {
            "chem": {"transport": "streamable_http", "url": str(settings.chem_url)},
            "lit": {"transport": "streamable_http", "url": str(settings.lit_url)},
        }
    client = MultiServerMCPClient(connections)
    async with (
        client.session("chem") as chem_session,
        client.session("lit") as lit_session,
        asyncio.TaskGroup() as probes,
    ):
        sessions = (("chem", chem_session), ("lit", lit_session))
        all_tools: list[BaseTool] = []
        for server, session in sessions:
            source = {MCP_SERVER: server}
            if server == "lit":
                source[MCP_LIT_MODE] = lit_env.get("LIT_MCP_MODE", DEFAULT_LIT_MODE)
            for tool in await load_mcp_tools(session):
                metadata = {} if tool.metadata is None else tool.metadata
                tool.metadata = {**metadata, **source}
                all_tools.append(tool)

        watches = []
        if settings.chem_url is not None:
            watches = [
                probes.create_task(_watch_http_session(server, session))
                for server, session in sessions
            ]
        try:
            yield all_tools
        finally:
            for watch in watches:
                watch.cancel()
