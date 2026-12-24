# MAYA ops runbook (public Alpha)

Operator guide for hosted deploys (Render Docker / self-hosted). Visitors still
bring their own OpenAI key and Unpaywall email in the browser.

## Deploy checklist

1. Repo includes `Dockerfile`, `render.yaml`, and a built `gui-maya/dist/`.
2. Host env (required for a public URL):
   - `MAYA_SITE_ACCESS_CODE` — shared gate code
   - `MAYA_SITE_AUTH_SECRET` — signs login cookies; random, at least 32 characters

   The server exits at startup if either is missing. `MAYA_ALLOW_INSECURE_OPEN_ACCESS=1` allows an open demo.
3. Host env (set by `render.yaml` / Dockerfile; verify in dashboard):
   - `MAYA_MEMORY_ENABLED=0`
   - `MAYA_TEAM2_ENABLED=1`
   - `MAYA_RATE_LIMIT_ENABLED=1`
   - `MAYA_TRUSTED_PROXY_HOPS=3` on Render (`1` behind one Caddy/nginx)
   - `MAYA_MCP_COMMAND=python -m maya_papers_mcp`
   - low-RAM caps (`MAYA_MAX_ANALYSIS_TASKS=1`, etc.)
4. **Do not** set `OPENAI_API_KEY` or `UNPAYWALL_EMAIL` on the server; public mode ignores them.
5. Confirm `GET /api/health` returns `{"status":"ok",...}` without login.
6. Confirm unauthenticated `GET /api/conductor/readiness` returns **401** when the access code is set.
7. Check the proxy setting: load the site from two networks and confirm that `client_ip` in the access log shows each one's real public address, not a shared or internal one.
8. Log in with the access code; home page readiness indicators work after the visitor saves Settings + Database.

### Custom domain + DNS (Render)

1. Render → service → **Settings → Custom Domains** → add `maya.example.com`.
2. At your DNS provider, create the record Render shows (usually CNAME to `*.onrender.com`, or A/AAAA if required).
3. Wait for certificate provisioning (Render TLS). Use **https://** only.
4. Optional: set the apex domain to redirect to `www` (or the reverse) in DNS/host settings.
5. Re-test health + access gate on the custom hostname. If your own proxy or CDN sits in front of Render, add one to `MAYA_TRUSTED_PROXY_HOPS`.

Self-host: put Caddy/nginx in front of uvicorn on port `8002` (see root README HTTPS section).

## Dry-run before go-live

**Local (no Docker required):**

```powershell
.\scripts\deploy-dry-run.ps1
```

```bash
chmod +x scripts/deploy-dry-run.sh
./scripts/deploy-dry-run.sh
```

**Docker (when Docker is installed):**

```bash
docker build -t maya .
docker run --rm -p 127.0.0.1:8002:8002 \
  -e MAYA_SITE_ACCESS_CODE=dry-run-code \
  -e MAYA_SITE_AUTH_SECRET=dry-run-auth-secret-not-for-production-use \
  maya
# then curl http://localhost:8002/api/health
```

CI also builds the image and smoke-tests it on pull requests and on pushes to `main` (`docker` job).

## Logging and monitoring

- Platform logs (Render **Logs** tab) capture uvicorn + Maya JSON access lines.
- Each `/api/*` response logs one JSON object (`maya.access`): `method`, `path`, `status`, `duration_ms`, `client_ip`.
- Bodies, cookies and query strings are not logged. Errors appear as `event: Type: message [file:line]` with keys, URL query strings and paths removed; clients only get a general message, so look here for the cause.
- OOM kills often show as process exit / restart with no graceful `job_error`. Look for:
  - sudden service restart
  - clients getting **502** while polling `/api/conductor/{id}/status`
  - host memory metrics pegged near the plan limit

Useful filters: `status":429`, `status":401`, `status":502`, `error":true`, `/api/conductor/start`.

## Incident playbooks

### HTTP 429 (Maya rate limit)

- Symptom: JSON detail about rate limit; `Retry-After` header.
- Action: wait, or raise `MAYA_RL_*` for a private deploy. "Too many failed logins" means the limit on wrong codes from all addresses together (`MAYA_RL_LOGIN_FAILURES_PER_HOUR`) was reached: login is paused for up to an hour, people already signed in continue, and a restart resets it. Rotate `MAYA_SITE_ACCESS_CODE` if it leaked.
- "Too many runs are in progress" / "The server is full": `MAYA_MAX_CONCURRENT_RUNS` / `MAYA_MAX_OPEN_SESSIONS`.

### HTTP 429 (arXiv / Semantic Scholar)

- Symptom: search stalls or MCP probe fails with provider rate messages.
- Action: retry later; lower `MAYA_MAX_SEARCH_TASKS` / grader workers; encourage a Semantic Scholar API key in Database settings.

### 502 / host drop during Team 2 (likely OOM)

1. Confirm low-RAM env matches README table (`MAYA_MAX_ANALYSIS_TASKS=1`).
2. Wait for health green — in-memory sessions are gone after restart.
3. Ask users to select fewer G3 papers or set `MAYA_MAX_PAPERS_TO_ANALYZE=3`.
4. Upgrade RAM (≥1 GB) if free tier keeps dying.

### Stuck run (job_running never clears)

- Public mode has no durable checkpoint. Cancel in the UI: the run stops at its next progress step and keeps its slot until then.
- Idle sessions expire after `MAYA_SESSION_TTL_MIN`; every session ends after `MAYA_SESSION_MAX_AGE_HOURS`.
- Restarting the service clears all in-memory sessions (expected on free tier).

### Wrong access code / lockout

- Login bucket: `MAYA_RL_LOGIN_PER_HOUR` (default 30/IP).
- Rotate code in host secrets; redeploy or restart so env reloads.
- Existing cookies become invalid if the code or `MAYA_SITE_AUTH_SECRET` changes — users re-enter the code.

### Credential / privacy wipe behavior

On startup in public mode (`MAYA_MEMORY_ENABLED=0`), Maya deletes shared:

- `data/llm_settings.json`
- `data/mcp_settings.json`
- `data/research_settings.json`
- everything in `data/user_uploads/`

It also removes provider keys from its own environment. Visitor secrets are stored only in browser `localStorage`; the server holds them in memory while a step of their run is in progress.

Uploads are deleted when a run ends, is cancelled or expires, so a restart is all that is needed to clear a server completely.

### Health check failing

1. Open platform logs for the boot error. `UnsafeStartupError` names the missing or weak variable.
2. Confirm `gui-maya/dist` was copied into the image.
3. Confirm `MAYA_MCP_COMMAND=python -m maya_papers_mcp` and the package installed in the image.
4. Hit `/api/health` directly (bypasses site auth).

## Env reference (ops-critical)

| Variable | Public expectation |
|----------|-------------------|
| `MAYA_MEMORY_ENABLED` | `0` |
| `MAYA_TEAM2_ENABLED` | `1` (or `0` to disable G3) |
| `MAYA_SITE_ACCESS_CODE` | set in secrets |
| `MAYA_SITE_AUTH_SECRET` | set in secrets (32+ random characters) |
| `MAYA_TRUSTED_PROXY_HOPS` | number of proxies (`3` on Render) |
| `MAYA_LLM_BASE_URL_ALLOWLIST` | unset, or https endpoints you trust |
| `MAYA_RATE_LIMIT_ENABLED` | `1` |
| `OPENAI_API_KEY` / `UNPAYWALL_EMAIL` | **unset** on server |

Full config list: module docstring in `src/maya/config.py` and `.env.example`.
