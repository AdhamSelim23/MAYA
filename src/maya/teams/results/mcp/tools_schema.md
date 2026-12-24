# Papers MCP — full-text tool contract

**Implementation:** `mcp-servers/maya-papers` (`get_paper_fulltext` via Unpaywall OA PDF or arXiv PDF).

Tool names must match:

- `MAYA_MCP_TOOL_FULLTEXT` (default: `get_paper_fulltext`)

Connection (Team 2 uses Results overrides when set):

- `UNPAYWALL_EMAIL` — required for Unpaywall
- `MAYA_RESULTS_MCP_COMMAND` — optional override; else `MAYA_MCP_COMMAND` (e.g. `python -m maya_papers_mcp`)
- `MAYA_RESULTS_MCP_ARGS` — optional JSON array; else `MAYA_MCP_ARGS`

Team 1 search tools: `teams/research/mcp/tools_schema.md`.

---

## `get_paper_fulltext`

**Purpose:** Load full paper text for Team 2 Researcher.

**Request (arguments):**

```json
{
  "candidate_id": "cand_8f3a2b",
  "doi": "10.1000/xyz",
  "url": "https://doi.org/10.1000/xyz",
  "title": "Efficient Transformers on Edge Devices"
}
```

| Field | Type | Required |
|-------|------|----------|
| `candidate_id` | string | yes |
| `doi` | string | no (recommended when available) |
| `url` | string | no |
| `title` | string | no (fallback label) |

**Response (preferred — sectioned):**

```json
{
  "paper": {
    "title": "Efficient Transformers on Edge Devices",
    "source": "mcp_papers",
    "sections": [
      {
        "section_id": "sec_0",
        "title": "Abstract",
        "text": "We study quantization...",
        "order": 0
      },
      {
        "section_id": "sec_1",
        "title": "Introduction",
        "text": "Edge deployment requires...",
        "order": 1
      }
    ]
  }
}
```

**Response (alternate — plain body):**

```json
{
  "document": {
    "title": "Survey Paper",
    "plain_text": "Full article text in one block..."
  }
}
```

Mapped to a single section `sec_0` / `Body` by `mapper.py`.

**Abstract only:** when no full text is found, the server may return the abstract. `source` then ends in `_abstract` (e.g. `openalex_abstract`), and MAYA analyses and labels the paper as "Abstract only".

**Field aliases:** `sections` | `parts` | `chunks`; `plain_text` | `full_text` | `body` | `text` | `content`.

---

## `highlight_sections` (in-process, not MCP)

**Purpose:** Record LLM-proposed highlights with quote validation against fetched sections.

Implemented in `highlight_tool.py`. Input shape: `HighlightRecordInput` in Team 2 schemas.

Rules:

- `quote` must appear in the named section's `text` (case-sensitive; whitespace-normalized fallback).
- Invalid rows are rejected; error message returned for LLM retry.

---

## Maya usage

Phase 3: `fetch_paper_fulltext()` → `mcp_payload_to_fullpaper()` → cache in graph state.

Phase 4: Researcher binds `highlight_sections` as a LangChain tool over cached `FullPaperDocument`.

Do not fabricate full text on MCP error; return `FetchFulltextResult.error` and a failed `PaperAnalysis`.
