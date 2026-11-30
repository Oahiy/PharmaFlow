import pytest
from pydantic import ValidationError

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
