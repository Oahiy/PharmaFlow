"""Command-line transport options shared by the two FastMCP servers."""

from argparse import ArgumentParser

from fastmcp import FastMCP


def run_server(mcp: FastMCP) -> None:
    parser = ArgumentParser(
        description=f"Run {mcp.name} over stdio or Streamable HTTP."
    )
    parser.add_argument(
        "--transport", choices=("stdio", "streamable-http"), default="stdio"
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    if args.transport == "stdio":
        mcp.run(transport="stdio", show_banner=False)
    else:
        mcp.run(
            transport="streamable-http",
            host=args.host,
            port=args.port,
            stateless_http=False,
            show_banner=False,
        )
