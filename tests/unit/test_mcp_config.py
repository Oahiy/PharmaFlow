import asyncio
import logging

import pytest
from mcp import McpError
from mcp.types import ErrorData
from pydantic import ValidationError

from agent import mcp_client
from agent.config import MCPSettings


@pytest.mark.parametrize(
    ("environment", "error"),
    [
        ({"CHEM_MCP_URL": "http://chem-mcp:8000/mcp"}, "必须同时设置或同时省略"),
        ({"LIT_MCP_URL": "http://lit-mcp:8000/mcp"}, "必须同时设置或同时省略"),
        (
            {"CHEM_MCP_URL": "ftp://chem-mcp/mcp", "LIT_MCP_URL": "http://lit-mcp/mcp"},
            "CHEM_MCP_URL",
        ),
    ],
)
def test_mcp_urls_must_be_a_valid_http_pair(monkeypatch, environment, error):
    for name in ("CHEM_MCP_URL", "LIT_MCP_URL"):
        monkeypatch.delenv(name, raising=False)
    for name, value in environment.items():
        monkeypatch.setenv(name, value)
    with pytest.raises(ValidationError, match=error):
        MCPSettings.from_env()


async def test_http_probe_tolerates_transient_failures_and_resets_counter(
    monkeypatch, caplog
):
    monkeypatch.setattr(mcp_client, "_HTTP_PING_INTERVAL_SECONDS", 0.001)
    monkeypatch.setattr(mcp_client, "_HTTP_PING_TIMEOUT_SECONDS", 0.05)
    monkeypatch.setattr(mcp_client, "_HTTP_PING_MAX_FAILURES", 3)

    outcomes = iter(
        [
            TimeoutError("slow"),
            McpError(ErrorData(code=-32000, message="blip")),
            None,
            TimeoutError("slow-again"),
            TimeoutError("slow-again-2"),
            None,
        ]
    )
    done = asyncio.Event()

    class FakeSession:
        async def send_ping(self):
            try:
                outcome = next(outcomes)
            except StopIteration:
                done.set()
                await asyncio.Event().wait()
            if outcome is not None:
                raise outcome

    with caplog.at_level(logging.WARNING, logger=mcp_client.__name__):
        task = asyncio.create_task(mcp_client._watch_http_session("lit", FakeSession()))
        await asyncio.wait_for(done.wait(), timeout=2)
        assert not task.done()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    warnings = [
        record.message
        for record in caplog.records
        if "lit-mcp 会话探活失败" in record.message
    ]
    assert len(warnings) == 4


async def test_http_probe_fails_after_consecutive_limit(monkeypatch):
    monkeypatch.setattr(mcp_client, "_HTTP_PING_INTERVAL_SECONDS", 0.001)
    monkeypatch.setattr(mcp_client, "_HTTP_PING_TIMEOUT_SECONDS", 0.05)
    monkeypatch.setattr(mcp_client, "_HTTP_PING_MAX_FAILURES", 3)

    calls = 0

    class DeadSession:
        async def send_ping(self):
            nonlocal calls
            calls += 1
            raise McpError(ErrorData(code=404, message="Session terminated"))

    with pytest.raises(
        RuntimeError, match=r"lit-mcp 会话探活失败（连续 3 次）.*Session terminated"
    ):
        await mcp_client._watch_http_session("lit", DeadSession())
    assert calls == 3
