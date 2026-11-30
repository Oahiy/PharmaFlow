FROM python:3.12-slim AS dependencies

COPY --from=ghcr.io/astral-sh/uv:0.13.9 /uv /usr/local/bin/uv

RUN apt-get update \
    && apt-get install -y --no-install-recommends libxext6 libxrender1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    FASTMCP_ENV_FILE=/dev/null

FROM dependencies AS chem-mcp
COPY mcp_servers/__init__.py mcp_servers/transport.py ./mcp_servers/
COPY mcp_servers/chem/ ./mcp_servers/chem/
COPY data/candidates.csv ./data/
CMD ["python", "-m", "mcp_servers.chem.server", "--transport", "streamable-http", "--host", "0.0.0.0"]

FROM dependencies AS lit-mcp
COPY mcp_servers/__init__.py mcp_servers/transport.py ./mcp_servers/
COPY mcp_servers/lit/ ./mcp_servers/lit/
COPY rag/ ./rag/
COPY data/corpus/chunks.jsonl ./data/corpus/
ENV FASTEMBED_CACHE_PATH=/opt/fastembed_cache
RUN python -m rag.download_models
CMD ["sh", "-c", "python -m rag.index --if-needed && exec python -m mcp_servers.lit.server --transport streamable-http --host 0.0.0.0"]

FROM dependencies AS api
COPY agent/ ./agent/
COPY api/ ./api/
COPY mcp_servers/ ./mcp_servers/
COPY rag/ ./rag/
COPY sandbox/ ./sandbox/
COPY skills/ ./skills/
COPY data/candidates.csv ./data/
CMD ["python", "-m", "uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]

FROM dependencies AS ui
COPY mcp_servers/__init__.py ./mcp_servers/
COPY mcp_servers/chem/__init__.py mcp_servers/chem/models.py ./mcp_servers/chem/
COPY ui/ ./ui/
CMD ["python", "-m", "streamlit", "run", "ui/app.py", "--server.address=0.0.0.0", "--server.port=8501", "--server.headless=true"]
