"""Run the API and exit with an error if its ASGI lifespan fails."""

import argparse

import uvicorn


class APIServer(uvicorn.Server):
    @property
    def lifespan_failed(self) -> bool:
        return self.lifespan.error_occurred or self.lifespan.shutdown_failed

    async def on_tick(self, counter: int) -> bool:
        # Uvicorn keeps serving HTTP after a post-startup lifespan failure.
        return self.lifespan_failed or await super().on_tick(counter)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    server = APIServer(
        uvicorn.Config(
            "api.main:app",
            host=args.host,
            port=args.port,
            lifespan="on",
            timeout_graceful_shutdown=5,
        )
    )
    server.run()
    return int(server.lifespan_failed)


if __name__ == "__main__":
    raise SystemExit(main())
