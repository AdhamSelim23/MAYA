# Documentation

This public publish bundle ships runnable code and the root [README](../README.md). Long-form internal architecture drafts are **not** included.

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
| `MAYA_MEMORY_ENABLED=0` | yes (`render.yaml`) | No save-to-memory; client credentials only; sequential fulltext |
| `MAYA_TEAM2_ENABLED=1` | yes | G3 paper analysis available |
