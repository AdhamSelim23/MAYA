# Changelog

All notable changes to this MAYA publish bundle are documented here.

## [0.3.2-alpha] — 2026-12-24

Pre-release. Makes the first start on Windows and the paper selection page clearer.

### Fixed

- The Windows start command in the README could be refused, because Windows blocks downloaded scripts by default. The README now gives a command that works.

### Changed

- The paper selection page says when it shows only the highest-scoring of the accepted papers.

## [0.3.1-alpha] — 2026-12-24

Pre-release. Fixes how papers read from their abstract only are shown, and removes unused code.

### Fixed

- Papers for which only an abstract could be found were shown as if the full text had been read. They are now labelled "Abstract only", and the summary writer is told as well.
- The "Abstract only" label no longer wraps onto two lines next to a long title.

### Removed

- The development servers that ran a single team (`maya.teams.research.api` and `maya.teams.results.api`). Use `maya.conductor.api.server`.
- `scripts/secret-scan.ps1`; CI scans the full history with gitleaks.
- Unused code, and the design mockups in `imgs/Frontend design/`.

## [0.3.0-alpha] — 2026-12-24

Pre-release. Security hardening, and easier use on your own computer.

### Action needed when upgrading

- **Public mode does not start** without `MAYA_SITE_ACCESS_CODE` and a random `MAYA_SITE_AUTH_SECRET` of 32+ characters (or `MAYA_ALLOW_INSECURE_OPEN_ACCESS=1` for an open demo). Everyone has to log in again.
- **Local use:** the start scripts listen on `127.0.0.1` (override with `HOST`), and a network address requires an access code. `.env.example` now defaults to local mode; change `MAYA_MEMORY_ENABLED` to `1` in an older `.env`.
- Behind a proxy, set `MAYA_TRUSTED_PROXY_HOPS` (already `3` in `render.yaml`), otherwise all visitors share one rate limit.
- Custom LLM base URLs in public mode must be listed in `MAYA_LLM_BASE_URL_ALLOWLIST`.

### Fixed

- A crafted resume request could make the server read local files or call internal addresses. Clients can no longer set upload fields, and all outbound paper requests use one client that refuses non-public addresses, including after redirects and DNS changes.
- Visitor keys were written to the process environment during connection tests and could end up in another visitor's session. Public mode no longer uses the environment for keys, and never falls back to a server key.
- A saved key could be sent to a different server by changing only the base URL or a database's API URL, in the settings or when starting or resuming a run.
- Sessions could be replaced by choosing their id, and uploads were readable without the owner token after a restart.
- Rate limits trusted an address written by the client.
- The start scripts stopped after creating `.env` and had to be run twice the first time.
- In local mode, uploaded PDFs were listed in the results but never analysed.
- Upload size was checked only after reading the whole file.
- The page could report "Lost contact with the server" during paper analysis although the run was still going, because looking up PDF links on a rate-limited Semantic Scholar blocked it for minutes.
- Error messages and logs could contain keys, request URLs, server paths or parts of upstream responses.
- PDF downloads failed for papers with non-Latin titles, and in public mode for papers with a DOI.
- Fresh installs picked up `mcp` 2.x, which the papers server does not support. Dependencies now have upper bounds.

### Added

- Expiry of idle sessions, limits on concurrent runs and open sessions, and deletion of uploads when a run ends, expires or is cancelled. Cancelling in the UI now stops the run on the server.
- Limits on PDF pages, extracted text and uploads per run; a limit on wrong access codes across all addresses; allowed host names (`MAYA_ALLOWED_HOSTS`).
- `docker compose up --build` runs MAYA in local mode on your own computer, with settings and saved runs kept in a volume.
- `MAYA_PAPERS_USE_PROXY=1` sends paper searches and downloads through your proxy (local mode only).
- `SECURITY.md`, `.dockerignore`, a non-root container, and gitleaks, pip-audit and npm audit in CI.

### Changed

- Downloads send the owner token in a header; it is no longer accepted in URLs.
- Public mode searches OpenAlex only, enforced on the server, and hides API docs, the MCP probe and the memory lookup.
- In public mode, an uploaded PDF can not be downloaded again once its run has finished. In local mode it stays available until the results expire.
- Paper searches and downloads ignore `HTTP_PROXY`/`HTTPS_PROXY` unless `MAYA_PAPERS_USE_PROXY=1` is set.
- The README covers running MAYA yourself first; hosting has its own section.
- vite 5 → 6 (build tool only), which clears the remaining npm audit findings.

## [0.2.0] — 2026-09-06

First **public Alpha** cut of the online-ready bundle (GitHub + Docker/Render).

### Added

- MIT license, hardened `.gitignore`, and package metadata
- Site access code gate (HttpOnly session cookie) for public URLs
- Per-IP rate limits for start/login/settings probes and general API traffic
- Device-only visitor credentials/settings (`localStorage`); no shared-disk secrets in public mode
- Per-run credential registry + session owner tokens for concurrent visitors
- Team 2 enablement independent of memory (`MAYA_TEAM2_ENABLED`)
- Free-tier OOM-oriented caps in `Dockerfile` / `render.yaml` and host-drop UI messaging
- GitHub Actions CI (ruff, pytest, ESLint/Prettier, GUI build, Docker smoke)
- Deploy dry-run scripts and ops runbook (`docs/runbook.md`)
- JSON `/api/*` access logging (no bodies or secrets)

### Known Alpha limitations

- Expect rough edges; not a production SLA
- **You pay** for your own LLM tokens (and any paid literature APIs you configure)
- Public mode does not save runs to shared memory; process restart drops in-memory sessions
- Free-tier hosts (~512 MB) may OOM during Team 2 PDF analysis (502 / host restart)
- Literature search on the public Alpha path is oriented around OpenAlex (+ Unpaywall); deep search needs a Semantic Scholar key on-device
- MCP tool calls are serialized (one stdio transport); heavy concurrent use is best-effort
- Site access is a shared code, not per-user accounts

### Hygiene (release scan)

- Secret scan script: `scripts/secret-scan.ps1` (no committed API keys / private keys / local `.env`)
- `pip-audit -r requirements.txt` and `npm audit --omit=dev` reported nothing at the time; build tools were not covered

## [0.1.0] — prior

Internal Alpha snapshot before the publish-readiness pass.
