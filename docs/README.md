# Documentation

This repository ships runnable code and the root [README](../README.md). Long-form internal architecture drafts are **not** included.

## Where contracts live

| Area | Source of truth |
|------|-----------------|
| Team 1 research types | [`src/maya/teams/research/schemas/`](../src/maya/teams/research/schemas/) |
| Team 2 results types | [`src/maya/teams/results/schemas/`](../src/maya/teams/results/schemas/) |
| Conductor / memory types | [`src/maya/conductor/schemas/`](../src/maya/conductor/schemas/), [`src/maya/memory/schemas/`](../src/maya/memory/schemas/) |
| Config / env vars | [`src/maya/config.py`](../src/maya/config.py) module docstring |
| Papers MCP tools | [`mcp-servers/maya-papers/README.md`](../mcp-servers/maya-papers/README.md) |

Some Python modules still mention historical filenames such as `docs/team1-research-phase1-architecture.md`. Treat those as design notes from earlier phases; use the schema packages above as the current contract.

## Public Alpha behavior

| Setting | Public default | Effect |
|---------|----------------|--------|
| `MAYA_MEMORY_ENABLED=0` | yes (`render.yaml`) | No save-to-memory; client credentials only; sequential fulltext; wipe shared settings files on startup |
| `MAYA_TEAM2_ENABLED=1` | yes | G3 paper analysis available |
| `MAYA_SITE_ACCESS_CODE` | required | Shared access gate for `/api/*` (UI login + session cookie) |
| `MAYA_SITE_AUTH_SECRET` | required | Signs login cookies; random, 32+ characters |
| `MAYA_TRUSTED_PROXY_HOPS` | `3` on Render | Which `X-Forwarded-For` entry rate limits use |
| `MAYA_RATE_LIMIT_ENABLED` | `1` on Render | Per-IP limits on start/login/probes/API |

## Ops

See [runbook.md](runbook.md) for deploy dry-run, custom domain/DNS, incident playbooks (429/OOM/stuck runs), credential wipe behavior, and logging.

Release notes: [CHANGELOG.md](../CHANGELOG.md).

## Privacy (public mode)

Visitor API keys and settings are stored in the browser only. Shared server files under `data/` for LLM/MCP/research settings are not used (and are deleted on startup). Credentials are registered per run (`maya_cred_id`) so concurrent visitors do not share keys; every request for a run must present its owner token. Uploaded PDFs are deleted when the run ends.

## HTTPS and rate limits

See the root [README](../README.md) sections **HTTPS** and **Rate limit defaults**. Render terminates TLS for you; self-host with Caddy/nginx in front of uvicorn.
