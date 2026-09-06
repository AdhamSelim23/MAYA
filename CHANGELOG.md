# Changelog

All notable changes to this MAYA publish bundle are documented here.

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
- `pip-audit -r requirements.txt`: no known vulnerabilities (as of release cut)
- `npm audit --omit=dev`: 0 vulnerabilities (as of release cut)

## [0.1.0] — prior

Internal Alpha snapshot before the publish-readiness pass.
