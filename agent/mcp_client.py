"""Keep both MCP sessions open for the lifetime of the agent."""

import os
import sys
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager

from langchain_core.tools import BaseTool
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_mcp_adapters.sessions import Connection
from langchain_mcp_adapters.tools import load_mcp_tools

from mcp_servers.chem.datasets import derived_directory, upload_directory
from mcp_servers.lit.config import DEFAULT_LIT_MODE

from .config import PROJECT_ROOT, MCPSettings

MCP_SERVER = "mcp_server"
MCP_LIT_MODE = "lit_mcp_mode"


def lit_env_from_process() -> dict[str, str]:
    return {
        name: os.environ[name]
        for name in (
            "LIT_MCP_MODE",
            "LIT_MCP_RECORDINGS_DIR",
            "NCBI_API_KEY",
            "QDRANT_URL",
            "FASTEMBED_CACHE_PATH",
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
    ):
        chem_tools = await load_mcp_tools(chem_session)
        lit_tools = await load_mcp_tools(lit_session)
        for server, tools in (("chem", chem_tools), ("lit", lit_tools)):
            source = {MCP_SERVER: server}
            if server == "lit":
                source[MCP_LIT_MODE] = lit_env.get("LIT_MCP_MODE", DEFAULT_LIT_MODE)
            for tool in tools:
                metadata = {} if tool.metadata is None else tool.metadata
                tool.metadata = {**metadata, **source}
        yield [*chem_tools, *lit_tools]
