FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt pyproject.toml ./
COPY src ./src
COPY mcp-servers ./mcp-servers
COPY gui-maya/dist ./gui-maya/dist
COPY imgs ./imgs

RUN pip install --no-cache-dir -r requirements.txt \
    && pip install --no-cache-dir -e . --no-deps \
    && pip install --no-cache-dir -e ./mcp-servers/maya-papers --no-deps

# Run without root. Only data/ is writable: uploads are kept there during a run.
RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin maya \
    && mkdir -p data \
    && chown maya:maya data
USER maya

ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1
ENV MAYA_MEMORY_ENABLED=0
# Bundled literature-search MCP server (installed above). Needed for readiness.
ENV MAYA_MCP_COMMAND="python -m maya_papers_mcp"
ENV MAYA_MCP_ARGS="[]"

# --- Low-memory defaults for small (e.g. 512 MB) free-tier hosts ---
# Team 2 reads full PDFs; without these caps, parallel researchers can exhaust
# RAM and the process is OOM-killed (clients then see 502 on /status polling).
ENV WEB_CONCURRENCY=1
ENV MAYA_RESEARCHER_FULLTEXT_UNLIMITED=0
ENV MAYA_FULLTEXT_BODY_MAX_CHARS=80000
ENV MAYA_MAX_ANALYSIS_TASKS=1
ENV MAYA_MAX_PAPERS_TO_ANALYZE=5
ENV MAYA_GRADER_WORKERS=2
ENV MAYA_SCORER_WORKERS=2

ENV PORT=8002
EXPOSE 8002

# Shell form so the platform-assigned $PORT (Render/Fly/Koyeb) is honored.
CMD ["sh", "-c", "uvicorn maya.conductor.api.server:app --host 0.0.0.0 --port ${PORT:-8002}"]
