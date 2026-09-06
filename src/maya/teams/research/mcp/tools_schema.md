# Academic papers MCP — tool contract

**Implementation:** `mcp-servers/maya-papers` (arXiv search + Unpaywall DOI/full text).

Tool names must match environment variables:

- `MAYA_MCP_TOOL_SEARCH` (default: `search_papers`)
- `MAYA_MCP_TOOL_GET_BY_DOI` (default: `get_paper_by_doi`)

Connection:

- `UNPAYWALL_EMAIL` — required by Unpaywall (also read by the MCP server)
- `MAYA_MCP_COMMAND` — e.g. `python -m maya_papers_mcp` after `pip install -e ./mcp-servers/maya-papers`
- `MAYA_MCP_ARGS` — optional JSON array of extra CLI args, e.g. `["--verbose"]`

`search_papers` uses **arXiv only**; `tags` in arguments are ignored by the server MVP.

---

## `search_papers`

**Purpose:** Keyword / tag search for scholarly works.

**Request (arguments):**

```json
{
  "query": "transformer efficiency edge devices",
  "limit": 20,
  "tags": ["tag_method", "tag_edge"]
}
```

| Field | Type | Required |
|-------|------|----------|
| `query` | string | yes |
| `limit` | integer | yes (≤ `MAYA_MAX_RESULTS_PER_TASK`) |
| `tags` | array of string | no |

**Response (either shape):**

```json
{
  "results": [
    {
      "title": "Efficient Transformers on Edge Devices",
      "abstract": "We study quantization...",
      "doi": "10.1000/xyz",
      "year": 2023,
      "authors": ["A. Author"],
      "url": "https://doi.org/10.1000/xyz",
      "id": "work:12345"
    }
  ]
}
```

Or a bare JSON array of paper objects.

**Field aliases** accepted by `mapper.py`: see `mapper.py` module docstring.

---

## `get_paper_by_doi` (optional)

**Purpose:** Fetch one work by DOI (enrichment; not required for Team 1 MVP).

**Request:**

```json
{
  "doi": "10.1000/xyz"
}
```

**Response:** Single paper object (same fields as one element of `results`).

---

## Maya usage

`SearchTask` carries `mcp_tool` and `mcp_args`. Phase 3 runs them via
`run_search_task()` → `mcp_record_to_candidate()` for each record.

Do not fabricate metadata if the tool returns an error; record a `FailedTask` instead.
