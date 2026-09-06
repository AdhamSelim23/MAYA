# maya-papers MCP server

Maya-compatible stdio MCP server for academic papers:

- **arXiv** — `search_papers` (keyword search + metadata)
- **Unpaywall** — `get_paper_by_doi`, open-access PDF resolution for `get_paper_fulltext`

## Install

From the Maya repo root:

```powershell
pip install -e ./mcp-servers/maya-papers
```

## Configure Maya

In Maya `.env`:

```env
UNPAYWALL_EMAIL=you@university.nl
MAYA_MCP_COMMAND=python -m maya_papers_mcp
```

Optional:

```env
ARXIV_MIN_INTERVAL_SEC=3.0
HTTP_TIMEOUT_SEC=60
PDF_MAX_MB=25
```

## Tools

| Tool | Description |
|------|-------------|
| `search_papers` | arXiv search (`query`, `limit`; `tags` ignored in MVP) |
| `get_paper_by_doi` | Unpaywall metadata + arXiv abstract enrichment |
| `get_paper_fulltext` | OA PDF via Unpaywall or arXiv; PyMuPDF text extraction |

## Limitations

- Search is **arXiv-only** (strong for CS/physics/math preprints).
- Unpaywall requires a **valid DOI** for publisher OA PDFs.
- Parallel Maya search tasks (`MAYA_MAX_SEARCH_TASKS` up to 6) each start a new MCP process; arXiv recommends ≥3s between requests — use `ARXIV_MIN_INTERVAL_SEC` and consider lowering `MAYA_MAX_SEARCH_TASKS` to 2–3.
- PDF text extraction quality varies; some papers may fail full-text fetch.

## Run standalone

```powershell
python -m maya_papers_mcp
```

## Tests

```powershell
cd mcp-servers/maya-papers
pip install -e ".[dev]"
pytest -q
```

Tests mock HTTP (no live arXiv/Unpaywall in CI).
