# MAYA ops runbook (public Alpha)

Operator guide for hosted deploys (Render Docker / self-hosted). Visitors still
bring their own OpenAI key and Unpaywall email in the browser.

## Deploy checklist

1. Repo includes `Dockerfile`, `render.yaml`, and a built `gui-maya/dist/`.
2. Host env (required for a public URL):
   - `MAYA_SITE_ACCESS_CODE` — shared gate code
   - `MAYA_SITE_AUTH_SECRET` — cookie HMAC secret (recommended)
3. Host env (set by `render.yaml` / Dockerfile; verify in dashboard):
   - `MAYA_MEMORY_ENABLED=0`
   - `MAYA_TEAM2_ENABLED=1`
   - `MAYA_RATE_LIMIT_ENABLED=1`
   - `MAYA_MCP_COMMAND=python -m maya_papers_mcp`
   - low-RAM caps (`MAYA_MAX_ANALYSIS_TASKS=1`, etc.)
4. **Do not** set `OPENAI_API_KEY` or `UNPAYWALL_EMAIL` on the server.
5. Confirm `GET /api/health` returns `{"status":"ok",...}` without login.
6. Confirm unauthenticated `GET /api/conductor/readiness` returns **401** when the access code is set.
7. Log in with the access code; home page readiness indicators work after the visitor saves Settings + Database.

### Custom domain + DNS (Render)

1. Render → service → **Settings → Custom Domains** → add `maya.example.com`.
2. At your DNS provider, create the record Render shows (usually CNAME to `*.onrender.com`, or A/AAAA if required).
3. Wait for certificate provisioning (Render TLS). Use **https://** only.
4. Optional: set the apex domain to redirect to `www` (or the reverse) in DNS/host settings.
5. Re-test health + access gate on the custom hostname.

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
docker run --rm -p 8002:8002 \
  -e MAYA_SITE_ACCESS_CODE=dry-run-code \
  -e MAYA_SITE_AUTH_SECRET=dry-run-secret \
  maya
# then curl http://localhost:8002/api/health
```

CI also builds the image and smoke-tests health/auth on every push (`docker` job).

## Logging and monitoring

- Platform logs (Render **Logs** tab) capture uvicorn + Maya JSON access lines.
- Each `/api/*` response logs one JSON object (`maya.access`): `method`, `path`, `status`, `duration_ms`, `client_ip`.
- Bodies, cookies, and API keys are **never** logged.
- OOM kills often show as process exit / restart with no graceful `job_error`. Look for:
  - sudden service restart
  - clients getting **502** while polling `/api/conductor/{id}/status`
  - host memory metrics pegged near the plan limit

Useful filters: `status":429`, `status":401`, `status":502`, `error":true`, `/api/conductor/start`.

## Incident playbooks

### HTTP 429 (Maya rate limit)

- Symptom: JSON detail about rate limit; `Retry-After` header.
- Action: wait, or raise `MAYA_RL_*` for a private deploy. For login hammering, rotate `MAYA_SITE_ACCESS_CODE` if it leaked.

### HTTP 429 (arXiv / Semantic Scholar)

- Symptom: search stalls or MCP probe fails with provider rate messages.
- Action: retry later; lower `MAYA_MAX_SEARCH_TASKS` / grader workers; encourage a Semantic Scholar API key in Database settings.

### 502 / host drop during Team 2 (likely OOM)

1. Confirm low-RAM env matches README table (`MAYA_MAX_ANALYSIS_TASKS=1`).
2. Wait for health green — in-memory sessions are gone after restart.
3. Ask users to select fewer G3 papers or set `MAYA_MAX_PAPERS_TO_ANALYZE=3`.
4. Upgrade RAM (≥1 GB) if free tier keeps dying.

### Stuck run (job_running never clears)

- Public mode has no durable checkpoint. Cancel in UI if available, or start a new run.
- Restarting the service clears all in-memory sessions (expected on free tier).

### Wrong access code / lockout

- Login bucket: `MAYA_RL_LOGIN_PER_HOUR` (default 30/IP).
- Rotate code in host secrets; redeploy or restart so env reloads.
- Existing cookies become invalid if `MAYA_SITE_AUTH_SECRET` changes — users re-enter the code.

### Credential / privacy wipe behavior

On startup in public mode (`MAYA_MEMORY_ENABLED=0`), Maya deletes shared:

- `data/llm_settings.json`
- `data/mcp_settings.json`
- `data/research_settings.json`

Visitor secrets stay in browser `localStorage` only. To clear **server** runtime artifacts:

```bash
# On a shell-capable host (not typical on Render free tier)
rm -rf data/user_uploads/*
# Optional: remove any accidental settings files
rm -f data/llm_settings.json data/mcp_settings.json data/research_settings.json
```

On Render: redeploy/restart wipes process memory; disk under `/app/data` may persist on some plans — treat uploads as ephemeral and never commit `data/`.

### Health check failing

1. Open platform logs for import/traceback on boot.
2. Confirm `gui-maya/dist` was copied into the image.
3. Confirm `MAYA_MCP_COMMAND=python -m maya_papers_mcp` and the package installed in the image.
4. Hit `/api/health` directly (bypasses site auth).

## Env reference (ops-critical)

| Variable | Public expectation |
|----------|-------------------|
| `MAYA_MEMORY_ENABLED` | `0` |
| `MAYA_TEAM2_ENABLED` | `1` (or `0` to disable G3) |
| `MAYA_SITE_ACCESS_CODE` | set in secrets |
| `MAYA_SITE_AUTH_SECRET` | set in secrets |
| `MAYA_RATE_LIMIT_ENABLED` | `1` |
| `OPENAI_API_KEY` / `UNPAYWALL_EMAIL` | **unset** on server |

Full config list: module docstring in `src/maya/config.py` and `.env.example`.
