<p align="center">
  <img src="imgs/logo_full.png" alt="MAYA" width="480" />
</p>

# MAYA — Literature Research Assistant (Alpha)

MAYA is a multi-agent literature research system. **Team 1** searches academic sources and ranks papers. **Team 2** reads full text and drafts structured answers. A web UI guides you through human review gates (G1–G3).

This folder is the **online-ready publish bundle**: no API keys or secrets are included. Each visitor adds their own **OpenAI API key** and **Unpaywall email** through the in-app **Settings** and **Database** drawers.

> **Alpha build** — expect rough edges.
>
> - **Team 1 + Team 2 (G1–G3)** are enabled by default (`MAYA_TEAM2_ENABLED=1`).
> - **Save-to-memory is off** on the public config (`MAYA_MEMORY_ENABLED=0`): runs are not persisted to a shared SQLite database; credentials stay client-side; Team 2 uses sequential fulltext to reduce RAM use.
> - Authentication is **not** built in yet — add it before exposing a public URL (see Public deployment notes).

## Requirements

- **Python 3.11+**
- **Internet access** (your LLM provider, arXiv/Unpaywall/OpenAlex/Semantic Scholar)
- **Node.js 18+** — only if you rebuild the UI from `gui-maya/src`

## Quick start (local)

### 1. Install and run

**Windows**

```powershell
.\start.ps1
```

**macOS / Linux**

```bash
chmod +x start.sh
./start.sh
```

Open **http://localhost:8002**

The start script creates `.venv` on first run, installs dependencies, and binds to `0.0.0.0` (set `PORT` to change the port).

### 2. Add your credentials in the UI

Before your first run, configure:

1. **Settings** (sidebar) — your LLM **model**, optional **base URL**, and **OpenAI API key** (from [platform.openai.com/api-keys](https://platform.openai.com/api-keys)). Saving runs a live connection test.
2. **Database** (sidebar) — your **Unpaywall email** (required for full-text PDFs) and a literature source. **OpenAlex** is the recommended default.

The readiness indicators on the home page turn green when both are connected.

You do **not** need to put `OPENAI_API_KEY` or `UNPAYWALL_EMAIL` in server environment variables for the public site.

### Optional: `.env` for local defaults

Copy `.env.example` to `.env` if you want default model names or MCP command paths on the server. Leave API keys empty — users enter their own in the UI.

## Docker

Build and run with your own `.env` mounted at runtime:

```bash
docker build -t maya .
docker run --rm -p 8002:8002 --env-file .env maya
```

## What's included

```
src/maya/                   Core Python package (Conductor, Team 1, Team 2)
mcp-servers/maya-papers/    Papers MCP server (search + full text)
gui-maya/dist/              Pre-built web UI (served by the API)
gui-maya/src/               UI source (optional rebuild)
imgs/                       Brand assets
docs/                       Doc index (contracts live in code schemas)
data/                       Runtime settings and uploads (created at runtime)
LICENSE                     MIT
requirements.txt
pyproject.toml
.env.example
start.ps1 / start.sh
Dockerfile
render.yaml
```

## Public deployment notes

- **No secrets on the server** — do not set `OPENAI_API_KEY` or `UNPAYWALL_EMAIL` in Render/Fly env vars. Visitors add their own in **Settings** and **Database**.
- **Memory save is disabled** (`MAYA_MEMORY_ENABLED=0`) — no shared SQLite; client-credentials-only mode; sequential Team 2 fulltext for low-RAM hosts.
- **Team 2 / G3 stays enabled** (`MAYA_TEAM2_ENABLED=1`) — independent of memory. Set to `0` only if you want search-and-rank without PDF analysis.
- **Add authentication** before exposing a public URL. Each research run uses significant LLM tokens (billed to whichever API key is currently saved in Settings).
- **Set rate limits** on your LLM provider and consider per-IP throttling at the reverse proxy.
- Use **HTTPS** (Caddy, nginx, or your host's TLS) in front of uvicorn.

### Deploy to Render (free tier)

1. Push this folder to a GitHub repo.
2. [render.com](https://render.com) → **New → Blueprint** → connect the repo (`render.yaml` is included).
3. Deploy — `MAYA_MEMORY_ENABLED=0` and `MAYA_TEAM2_ENABLED=1` are set automatically; **no API keys** in the dashboard.
4. Connect your custom domain under **Settings → Custom Domains** and update DNS as Render instructs.

## Troubleshooting

**Model not connected**

- Open **Settings** and save your model, base URL, and **your own** OpenAI API key.

**Database not connected**

- Open **Database**, enter **your Unpaywall email**, select **OpenAlex** (recommended), and save.

**HTTP 429 from arXiv or Semantic Scholar**

- Wait and retry, or lower `MAYA_MAX_SEARCH_TASKS` in `.env`.

**502 Bad Gateway during Team 2 analysis (out of memory)**

Team 2 reads full PDFs; on small hosts (e.g. Render's 512 MB free tier) parallel
researchers can exhaust RAM, the process is OOM-killed, and `/status` polling returns
502. The bundled `Dockerfile` / `render.yaml` set low-memory defaults to avoid this:

| Variable | Value | Effect |
|----------|-------|--------|
| `MAYA_MAX_ANALYSIS_TASKS` | `2` | Fewer parallel PDF readers |
| `MAYA_RESEARCHER_FULLTEXT_UNLIMITED` | `0` | Cap PDF text instead of loading it whole |
| `MAYA_FULLTEXT_BODY_MAX_CHARS` | `80000` | Hard cap on PDF body size |
| `MAYA_MAX_PAPERS_TO_ANALYZE` | `5` | Fewer papers per run |
| `MAYA_GRADER_WORKERS` / `MAYA_SCORER_WORKERS` | `2` | Lower Team 1 concurrency |

If 502s persist, lower these further (e.g. `MAYA_MAX_ANALYSIS_TASKS=1`,
`MAYA_MAX_PAPERS_TO_ANALYZE=3`) or upgrade to a host with more RAM (≥1 GB recommended).

## Rebuild the UI (optional)

```bash
cd gui-maya
npm install
npm run build
cd ..
```

Restart the API — it serves `gui-maya/dist` automatically.
