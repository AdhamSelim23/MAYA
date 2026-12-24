<p align="center">
  <img src="imgs/logo_full.png" alt="MAYA" width="480" />
</p>

# MAYA — Literature Research Assistant (Alpha)

**Version:** 0.3.2-alpha — see [CHANGELOG.md](CHANGELOG.md).

> [!WARNING]
> **This is a pre-release. Bugs can occur**, and features may change between versions. Check important results against the original papers. If something breaks, please [open an issue](../../issues) and leave out any API keys. For security problems, see [SECURITY.md](SECURITY.md).

MAYA is a multi-agent literature research system. **Team 1** searches academic sources and ranks papers. **Team 2** reads full text and drafts structured answers. A web UI guides you through human review gates (G1–G3).

**This repository is for running MAYA yourself.** Download it, start it on your own computer, and use your own API keys. No keys are included. You can also [host it for others](#hosting-maya-for-others), but that is optional and needs extra setup.

> **Good to know**
>
> - **What works:** the full workflow (Team 1 + Team 2, G1–G3), uploading your own PDFs, saving runs to local memory, PDF reports.
> - **Costs:** you pay your model provider for the tokens you use. Set a spending limit on your account.
> - **Privacy:** your keys, saved runs and uploaded PDFs stay on your computer. Prompts and paper text go to the model provider you choose; search terms go to the paper databases, and your Unpaywall email goes to Unpaywall.
> - **Security:** see [SECURITY.md](SECURITY.md) for how to report a problem.

## Requirements

- **Python 3.11+**
- **Internet access** (your LLM provider, arXiv/Unpaywall/OpenAlex/Semantic Scholar)
- **Node.js 20+** — only if you rebuild the UI from `gui-maya/src`

Or just **Docker**: see [Run it with Docker](#run-it-with-docker).

## Quick start

### 1. Install and run

**Windows** (in PowerShell, from the MAYA folder)

```powershell
powershell -ExecutionPolicy Bypass -File .\start.ps1
```

Windows blocks downloaded scripts by default ("cannot be loaded"). This command allows the start script for this run only and does not change your Windows settings.

**macOS / Linux**

```bash
chmod +x start.sh
./start.sh
```

Open **http://localhost:8002**

The start script creates `.venv` on first run, creates `.env` from `.env.example`, and installs dependencies. MAYA is then reachable **from this computer only** (`127.0.0.1`). Set `PORT` to change the port.

To reach it from other devices on your network, set `MAYA_SITE_ACCESS_CODE` in `.env` and start with `HOST=0.0.0.0`. MAYA refuses to listen on a network address without a code, because anyone who could connect would be able to use your saved keys. `MAYA_ALLOW_INSECURE_OPEN_ACCESS=1` overrides this.

> Upgrading from 0.2.0? The old `.env.example` set `MAYA_MEMORY_ENABLED=0`. Change it to `1` in your `.env` for local use, or MAYA will ask for an access code.

### 2. Add your credentials in the UI

Before your first run, configure:

1. **Settings** (sidebar) — your LLM **model**, optional **base URL**, and **API key** (from [platform.openai.com/api-keys](https://platform.openai.com/api-keys) for OpenAI). For another OpenAI-compatible service, or a model on your own computer (Ollama, LM Studio), enter its base URL. Saving runs a live connection test.
2. **Database** (sidebar) — your **Unpaywall email** (required for full-text PDFs) and a literature source. **OpenAlex** is the recommended default.

The readiness indicators on the home page turn green when both are connected.

A saved API key is only used with the base URL it was saved for. If you change the URL, enter the key again.

### Optional: `.env` for local defaults

`.env` can hold default model names, limits and your own keys. All variables are listed in `.env.example` and in the docstring of `src/maya/config.py`.

### Behind a proxy (university or company network)

By default, paper searches and downloads connect directly and ignore proxy settings. If your network requires a proxy, add this to `.env` and restart:

```bash
MAYA_PAPERS_USE_PROXY=1
HTTP_PROXY=http://proxy.example.edu:8080
HTTPS_PROXY=http://proxy.example.edu:8080
```

If you leave out the two addresses, MAYA uses the ones from your system settings on Windows and macOS. `NO_PROXY` is respected; SOCKS proxies are not supported. If your proxy inspects HTTPS traffic, also set `SSL_CERT_FILE` to its certificate file.

This is off by default because the proxy looks up addresses itself. MAYA still refuses links to internal addresses that it can recognise, but it can't check where the proxy finally connects. The option has no effect in public mode.

### Your files

- **Uploaded PDFs** stay available for download with the results of their run. They are deleted together with the results 24 hours after the run finishes, when you cancel the run, or when MAYA restarts.
- **Settings and saved runs** are kept in `data/` until you delete them.

## Run it with Docker

```bash
docker compose up --build
```

Open **http://localhost:8002** and add your keys in the app. This needs Docker Compose 2.24 or newer.

- MAYA is reachable from this computer only. Keep `127.0.0.1` in `compose.yaml`: without it, everyone on your network could use your saved keys.
- Settings, keys and saved runs are kept in the `maya-data` volume when you stop or update MAYA. `docker compose down` keeps it; `docker compose down -v` deletes it.
- For another port: `MAYA_PORT=9000 docker compose up`.
- If you have a `.env` file, its settings are used too.
- To use a model server on your computer, set the base URL to `http://host.docker.internal:11434/v1` (Ollama's port). The model server must accept connections from Docker.

Started without Compose, the image runs in public mode; see [Hosting MAYA for others](#hosting-maya-for-others).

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
SECURITY.md                 How to report a vulnerability
CHANGELOG.md
requirements.txt
pyproject.toml
.env.example
start.ps1 / start.sh        Run on your computer
compose.yaml                Run on your computer with Docker
Dockerfile
render.yaml
```

## Troubleshooting

**Model not connected**

- Open **Settings** and save your model, base URL and API key.

**Database not connected**

- Open **Database**, enter **your Unpaywall email**, select **OpenAlex** (recommended), and save.

**MAYA does not start: access code or secret required**

- The message says which variable is missing. For local use, check that `.env` has `MAYA_MEMORY_ENABLED=1` and that you start on `127.0.0.1`.

**Search finds nothing or "connection failed"**

- If your network requires a proxy, see [Behind a proxy](#behind-a-proxy-university-or-company-network).

**"Invalid host header"**

- In local mode MAYA answers only to `localhost` and IP addresses. Add other names to `MAYA_ALLOWED_HOSTS`.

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

## Hosting MAYA for others

Skip this section if you only use MAYA yourself.

Hosting uses **public mode** (`MAYA_MEMORY_ENABLED=0`): many visitors share one server and bring their own keys.

| | Local mode (default) | Public mode |
|---|---|---|
| `MAYA_MEMORY_ENABLED` | `1` | `0` |
| For | One person, on their own computer | Many visitors sharing one server |
| Keys | Saved in `data/` (or `.env`) and in your browser | Each visitor's own, kept in their browser; the server never uses keys of its own |
| Listens on | `127.0.0.1` | The network, behind an access code |
| Databases | OpenAlex, arXiv, Semantic Scholar | OpenAlex (Semantic Scholar key for full-text lookups) |
| Uploaded PDFs | Kept as long as the results | Deleted when the run finishes |

The Docker image runs in public mode by default, as a non-root user, and does not start without an access code and a signing secret:

```bash
docker build -t maya .
docker run --rm -p 127.0.0.1:8002:8002 \
  -e MAYA_SITE_ACCESS_CODE="choose-a-long-code" \
  -e MAYA_SITE_AUTH_SECRET="$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')" \
  maya
```

`.dockerignore` keeps `.env` files, `.git` and `data/` out of the image.

### What public mode does

- **Privacy** — the server receives a visitor's keys with each step of a run, holds them in memory while it works, then discards them. Questions, uploaded PDFs and results are held until the run ends or expires (2 hours idle by default).
- **Limits** — no per-user accounts, and PDF analysis is not guaranteed on hosts with 512 MB of memory.
- **No provider keys on the server** — do not set `OPENAI_API_KEY` or `UNPAYWALL_EMAIL` in Render/Fly env vars. They would be ignored: visitors add their own in **Settings** and **Database**, and there is no fallback to a server key.
- **Device-only user settings** — in public mode (`MAYA_MEMORY_ENABLED=0`), API keys and all visitor settings live in the browser (`localStorage`). The server does not save them to disk; it may use them only for that visitor’s request/run, then discard them. Each run gets its own credential bundle, which is never written to the process environment, and an owner token that every later request must present.
- **Memory save is disabled** (`MAYA_MEMORY_ENABLED=0`) — no shared SQLite; client-credentials-only mode; sequential Team 2 fulltext for low-RAM hosts.
- **Team 2 / G3 stays enabled** (`MAYA_TEAM2_ENABLED=1`) — independent of memory. Set to `0` only if you want search-and-rank without PDF analysis.
- **`MAYA_SITE_ACCESS_CODE` and `MAYA_SITE_AUTH_SECRET` are required.** The server does not start without them; the secret must be random and at least 32 characters. For an open demo without a code, set `MAYA_ALLOW_INSECURE_OPEN_ACCESS=1`. `/api/health` stays open for platform health checks.
- **Where the server connects** — paper sources are fixed to the official OpenAlex, arXiv and Semantic Scholar addresses. Visitors can only use OpenAI, plus any https endpoints you list in `MAYA_LLM_BASE_URL_ALLOWLIST`. Paper downloads follow links from the databases, but never to private, loopback, link-local or cloud-metadata addresses. These requests go out directly: `HTTP_PROXY`/`HTTPS_PROXY` are not used for them, and `MAYA_PAPERS_USE_PROXY` is ignored.
- **Cleanup** — uploaded PDFs are deleted when the run finishes, is cancelled or expires, and at startup. Idle runs and results expire after `MAYA_SESSION_TTL_MIN` (120 minutes). Download what you need before then; an uploaded PDF can not be downloaded again after the run has finished.
- **Capacity** — `MAYA_MAX_CONCURRENT_RUNS` (4; 2 on Render) and `MAYA_MAX_OPEN_SESSIONS` (50). Run a single worker: sessions live in process memory.
- **Not available in public mode** — `/docs`, `/redoc`, `/openapi.json`, `/api/conductor/mcp-probe` and the memory lookup.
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

Behind your own proxy, set `MAYA_TRUSTED_PROXY_HOPS=1` so that rate limits see each visitor's address (see below).

### Rate limit defaults (public mode)

| Bucket | Default | Env override |
|--------|---------|--------------|
| `POST /api/conductor/start` | 8 / hour / IP | `MAYA_RL_START_PER_HOUR` |
| `POST /api/auth/login` | 30 / hour / IP | `MAYA_RL_LOGIN_PER_HOUR` |
| Wrong access codes, all IPs together | 100 / hour | `MAYA_RL_LOGIN_FAILURES_PER_HOUR` |
| PDF uploads | 60 / hour / IP | `MAYA_RL_UPLOAD_PER_HOUR` |
| Settings connection tests | 40 / hour / IP | `MAYA_RL_PROBE_PER_HOUR` |
| Other `/api/*` (incl. status poll) | 180 / minute / IP | `MAYA_RL_API_PER_MINUTE` |

Disable with `MAYA_RATE_LIMIT_ENABLED=0` (the limit on wrong access codes stays on). Exceeded requests return HTTP **429** with `Retry-After`. After too many wrong codes, login pauses for everyone for up to an hour; people already signed in are not affected.

**Visitor addresses.** `X-Forwarded-For` can be written by anyone, so it is ignored unless `MAYA_TRUSTED_PROXY_HOPS` says how many proxies in front of MAYA append to it: `1` for one Caddy or nginx, `3` for Render (set in `render.yaml`). If it is too low, visitors share one limit; if it is too high, a visitor can fake an address. To check it, open the site and compare `client_ip` in the access log with your own public address.

### Deploy to Render (free tier)

1. Push this folder to a GitHub repo.
2. [render.com](https://render.com) → **New → Blueprint** → connect the repo (`render.yaml` is included).
3. In the Render dashboard, set `MAYA_SITE_ACCESS_CODE`. `MAYA_SITE_AUTH_SECRET` is generated for new services; if you already set your own, make sure it has at least 32 characters. The blueprint sets `MAYA_MEMORY_ENABLED=0`, `MAYA_TEAM2_ENABLED=1`, and `MAYA_RATE_LIMIT_ENABLED=1` automatically; **no OpenAI/Unpaywall keys** in the dashboard.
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

API access logs emit one JSON line per `/api/*` request (`method`, `path`, `status`, `duration_ms`, `client_ip`) — visible in Render/Fly logs. Request bodies, query strings and keys are not logged. Errors are logged with keys, URL query strings and file paths removed.

## Rebuild the UI (optional)

```bash
cd gui-maya
npm ci
npm run build
cd ..
```

Restart the API — it serves `gui-maya/dist` automatically. Prefer `npm ci` so installs match `gui-maya/package-lock.json`.

## Tests and CI

GitHub Actions (`.github/workflows/ci.yml`) runs ruff and both test suites on Python 3.11/3.12, ESLint/Prettier and the GUI build (which must match the committed `gui-maya/dist`), gitleaks over the full history, pip-audit and npm audit, and a Docker build with a smoke test.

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

`pytest` runs both suites: the API and security tests in `tests/`, and the papers server tests in `mcp-servers/maya-papers/tests/`.

After changing anything in `gui-maya/src`, run `npm run build` and commit `gui-maya/dist`: the Docker image copies it as is.
