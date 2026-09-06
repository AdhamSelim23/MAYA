<p align="center">
  <img src="imgs/logo_full.png" alt="MAYA" width="480" />
</p>

# MAYA — Literature Research Assistant (Alpha)

**Version:** 0.2.0 — see [CHANGELOG.md](CHANGELOG.md).

MAYA is a multi-agent literature research system. **Team 1** searches academic sources and ranks papers. **Team 2** reads full text and drafts structured answers. A web UI guides you through human review gates (G1–G3).

This folder is the **online-ready publish bundle**: no API keys or secrets are included. Each visitor adds their own **OpenAI API key** and **Unpaywall email** through the in-app **Settings** and **Database** drawers.

> **Alpha 0.2.0** — expect rough edges.
>
> - **What works:** Team 1 + Team 2 (G1–G3) with visitor-supplied credentials, site access gate, rate limits, Docker/Render deploy path.
> - **What doesn’t (yet):** shared save-to-memory, per-user accounts, strong multi-tenant SLA on free-tier RAM, guaranteed PDF analysis under 512 MB.
> - **Who pays for tokens:** **you** (the visitor). The host does not supply OpenAI or Unpaywall credentials. Set spend limits on your provider account.
> - **Privacy:** in public mode (`MAYA_MEMORY_ENABLED=0`), keys and settings stay in your browser; the server uses them only for your run, then discards them.
> - **Site access code** — set `MAYA_SITE_ACCESS_CODE` before exposing a public URL. Leave unset for open local use only.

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
CHANGELOG.md
requirements.txt
pyproject.toml
.env.example
start.ps1 / start.sh
Dockerfile
render.yaml
```

## Public deployment notes

- **No secrets on the server** — do not set `OPENAI_API_KEY` or `UNPAYWALL_EMAIL` in Render/Fly env vars. Visitors add their own in **Settings** and **Database**.
- **Device-only user settings** — in public mode (`MAYA_MEMORY_ENABLED=0`), API keys and all visitor settings live in the browser (`localStorage`). The server does not save them to disk; it may use them only for that visitor’s request/run, then discard them. Concurrent visitors each get an isolated credential bundle and session owner token so keys and runs do not cross.
- **Memory save is disabled** (`MAYA_MEMORY_ENABLED=0`) — no shared SQLite; client-credentials-only mode; sequential Team 2 fulltext for low-RAM hosts.
- **Team 2 / G3 stays enabled** (`MAYA_TEAM2_ENABLED=1`) — independent of memory. Set to `0` only if you want search-and-rank without PDF analysis.
- **Set `MAYA_SITE_ACCESS_CODE`** (and preferably `MAYA_SITE_AUTH_SECRET`) in the host env before a public URL goes live. The UI shows an access gate; `/api/health` stays open for platform health checks.
- **Rate limits** — in public mode, Maya applies per-IP limits on start/login/settings probes and general API traffic (`MAYA_RATE_LIMIT_*`). Also set spend limits on your OpenAI account. For heavier abuse protection, add proxy throttling (Cloudflare / nginx / Caddy).
- **HTTPS** — required for public URLs (see below). Never expose plain HTTP on the open internet.

### HTTPS

| Host | What to do |
|------|------------|
| **Render / Fly / similar PaaS** | TLS is terminated for you on the public URL / custom domain. Point DNS at the host and use `https://…` only. |
| **Docker on your VPS** | Put **Caddy** or **nginx** in front of uvicorn (`proxy_pass` / `reverse_proxy` to `127.0.0.1:8002`). Obtain certificates (Caddy automatic HTTPS, or Certbot + nginx). |
| **Local only** | `http://localhost:8002` is fine; do not port-forward without TLS. |

Example Caddyfile (self-host):

```caddy
maya.example.com {
  reverse_proxy 127.0.0.1:8002
}
```

### Rate limit defaults (public mode)

| Bucket | Default | Env override |
|--------|---------|--------------|
| `POST /api/conductor/start` | 8 / hour / IP | `MAYA_RL_START_PER_HOUR` |
| `POST /api/auth/login` | 30 / hour / IP | `MAYA_RL_LOGIN_PER_HOUR` |
| Settings connection tests | 40 / hour / IP | `MAYA_RL_PROBE_PER_HOUR` |
| Other `/api/*` (incl. status poll) | 180 / minute / IP | `MAYA_RL_API_PER_MINUTE` |

Disable with `MAYA_RATE_LIMIT_ENABLED=0`. Exceeded requests return HTTP **429** with `Retry-After`.

### Deploy to Render (free tier)

1. Push this folder to a GitHub repo.
2. [render.com](https://render.com) → **New → Blueprint** → connect the repo (`render.yaml` is included).
3. In the Render dashboard, set secret env vars `MAYA_SITE_ACCESS_CODE` and `MAYA_SITE_AUTH_SECRET`. Deploy sets `MAYA_MEMORY_ENABLED=0`, `MAYA_TEAM2_ENABLED=1`, and `MAYA_RATE_LIMIT_ENABLED=1` automatically; **no OpenAI/Unpaywall keys** in the dashboard.
4. Connect your custom domain under **Settings → Custom Domains** and update DNS as Render instructs (HTTPS is provided by Render).

### Deploy dry-run + ops runbook

Before go-live, smoke-test public mode (health open, readiness gated, login cookie unlocks API):

```powershell
.\scripts\deploy-dry-run.ps1
```

```bash
chmod +x scripts/deploy-dry-run.sh
./scripts/deploy-dry-run.sh
```

Full operator playbooks (429, OOM/502, stuck runs, credential wipe, DNS, logging): [docs/runbook.md](docs/runbook.md).

API access logs emit one JSON line per `/api/*` request (`method`, `path`, `status`, `duration_ms`, `client_ip`) — visible in Render/Fly logs. Request bodies and secrets are not logged.

## Troubleshooting

**Model not connected**

- Open **Settings** and save your model, base URL, and **your own** OpenAI API key.

**Database not connected**

- Open **Database**, enter **your Unpaywall email**, select **OpenAlex** (recommended), and save.

**HTTP 429 from Maya (rate limit)**

- Wait for the `Retry-After` header, or raise `MAYA_RL_*` limits in env if you are the only user on a private deploy.
- For login failures, slow down — repeated wrong access codes hit `MAYA_RL_LOGIN_PER_HOUR`.

**HTTP 429 from arXiv or Semantic Scholar**

- Wait and retry, or lower `MAYA_MAX_SEARCH_TASKS` in `.env`.

**502 Bad Gateway during Team 2 analysis (out of memory)**

Team 2 reads full PDFs; on small hosts (e.g. Render's 512 MB free tier) PDF
analysis can exhaust RAM, the process is OOM-killed, and `/status` polling returns
502 (or the browser shows a network error). The UI then explains that the host
likely restarted — the previous in-memory session cannot be resumed.

The bundled `Dockerfile` / `render.yaml` set low-memory defaults to reduce this:

| Variable | Value | Effect |
|----------|-------|--------|
| `MAYA_MAX_ANALYSIS_TASKS` | `1` | One PDF analysis task at a time |
| `MAYA_RESEARCHER_FULLTEXT_UNLIMITED` | `0` | Cap PDF text instead of loading it whole |
| `MAYA_FULLTEXT_BODY_MAX_CHARS` | `80000` | Hard cap on PDF body size |
| `MAYA_MAX_PAPERS_TO_ANALYZE` | `5` | Fewer papers per run |
| `MAYA_GRADER_WORKERS` / `MAYA_SCORER_WORKERS` | `2` | Lower Team 1 concurrency |
| `WEB_CONCURRENCY` | `1` | Single uvicorn worker |

Public mode (`MAYA_MEMORY_ENABLED=0`) also forces sequential fulltext loading.

**Operator checklist after a free-tier OOM**

1. Confirm Render env matches the table above (`MAYA_MAX_ANALYSIS_TASKS=1`).
2. Wait for the service health check to go green — old `session_id` values are gone.
3. Ask users to select fewer papers at G3, or set `MAYA_MAX_PAPERS_TO_ANALYZE=3`.
4. Check host metrics/logs for OOM / exit codes; upgrade to ≥1 GB RAM if it still dies.
5. Optionally add a reverse-proxy or larger plan before advertising heavy Team 2 use.

If 502s persist after the defaults, lower `MAYA_MAX_PAPERS_TO_ANALYZE` further or upgrade RAM.

## Rebuild the UI (optional)

```bash
cd gui-maya
npm ci
npm run build
cd ..
```

Restart the API — it serves `gui-maya/dist` automatically. Prefer `npm ci` so installs match `gui-maya/package-lock.json`.

## Tests and CI

GitHub Actions (`.github/workflows/ci.yml`) runs ruff + pytest on Python 3.11/3.12, and ESLint/Prettier + GUI build from the lockfile.

```bash
python -m pip install -r requirements.txt
pip install -e ".[dev]" --no-deps
pip install -e "./mcp-servers/maya-papers[dev]" --no-deps
ruff check src tests mcp-servers/maya-papers/src mcp-servers/maya-papers/tests
ruff format --check src tests mcp-servers/maya-papers/src mcp-servers/maya-papers/tests
pytest
```

```bash
cd gui-maya
npm ci
npm run lint
npm run format:check
npm run build
```

Conductor smoke tests live under `tests/` (health, site auth, public settings isolation, credential registry). Papers MCP unit tests live under `mcp-servers/maya-papers/tests/`.
