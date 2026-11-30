"""Expose the chem-mcp tools over stdio or Streamable HTTP."""

from fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import JSONResponse

from ..transport import run_server
from .tools import (
    compute_properties,
    enumerate_analogs,
    export_properties,
    filter_druglike,
)

mcp = FastMCP("chem-mcp")
mcp.tool(compute_properties)
mcp.tool(export_properties)
mcp.tool(filter_druglike)
mcp.tool(enumerate_analogs)


@mcp.custom_route("/health", methods=["GET"], include_in_schema=False)
async def health(request: Request) -> JSONResponse:
    return JSONResponse({"status": "ok"})


if __name__ == "__main__":
    run_server(mcp)
