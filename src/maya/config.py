"""
Configuration helpers for Maya.

Environment variables:

OpenAI-compatible LLM:
  OPENAI_API_KEY    — optional if using a local server (leave empty or null)
  OPENAI_BASE_URL   — custom API base URL (e.g. Ollama, LM Studio, proxy)
  OPENAI_MODEL      — chat model name (default: gpt-4o-mini)
  OPENAI_API_KEY_DUMMY — used when base_url is set but key is empty (default: not-needed)

Team 1 research (MCP and limits):
  MAYA_MAX_SEARCH_TASKS       — max parallel variant-focused search tasks (default: 6)
  MAYA_BROAD_TAG_SEARCH_TASKS — extra tag-only broad searches added after variant tasks (default: 3; 0=off)
  MAYA_BROAD_TAG_SEARCH_TERMS — max keywords per broad tag search (default: 5)
  MAYA_RECALL_SEARCH_TASKS    — extra recall archetype searchers (SLR, GenAI, etc.; default: 3; 0=off)
  MAYA_RECALL_SEARCH_LIMIT    — max papers per recall-oriented SearchTask (default: 75)
  MAYA_MAX_SEARCH_TERMS_PER_TASK — max keywords per focused SearchTask query (default: 6)
  MAYA_DEEP_SEARCH_MAX_TASKS  — cap deep-search reference tasks per run (default: 15)
  MAYA_DEEP_SEARCH_MAX_PARENTS — max hub papers used for deep search (default: 5)
  MAYA_DEEP_SEARCH_REF_LIMIT  — max papers resolved per deep-search ref task (default: 3)
  MAYA_MAX_RESULTS_PER_TASK   — max papers per focused SearchTask (default: 20; use 100 with S2 key)
  SEMANTIC_SCHOLAR_API_KEY    — Graph API key (1 req/s); loaded from .env
  MAYA_AUTO_ENABLE_SEMANTIC_SCHOLAR — set to 1 to switch active provider to S2 when key is in .env (default: 0)
  SEMANTIC_SCHOLAR_MIN_INTERVAL_SEC — min gap between S2 calls (default: 1.0 with key)
  MAYA_MCP_TOOL_SEARCH        — MCP tool name for search (default: search_papers)
  MAYA_MCP_TOOL_GET_BY_DOI    — MCP tool for DOI lookup (default: get_paper_by_doi)
  MAYA_MCP_COMMAND            — command to start MCP server (optional until Phase 3)
  MAYA_MCP_ARGS               — optional JSON array of extra CLI args (default: [])
  MAYA_PAPERS_USE_PROXY       — 1 = paper requests use HTTP(S)_PROXY (default: 0; ignored in public mode)
  MAYA_MCP_READ_TIMEOUT_SEC   — MCP tool call timeout (default: 120; keep > ARXIV_MAX_FETCH_SEC)

Team 2 results (analysis limits and MCP):
  MAYA_TEAM2_ENABLED          — set to 0 to disable G3 paper analysis (default: 1)
  MAYA_MAX_ANALYSIS_TASKS     — max parallel Researcher tasks (default: 10)
  MAYA_MAX_PAPERS_PER_TASK    — papers per Researcher before batching up (default: 1)
  MAYA_MAX_PAPERS_TO_ANALYZE  — max papers offered at G3 (default: 12; 0 = unlimited)
  MAYA_MCP_TOOL_FULLTEXT      — MCP tool for full paper text (default: get_paper_fulltext)
  MAYA_RESULTS_MCP_COMMAND    — optional override MCP command for Results team
  MAYA_RESULTS_MCP_ARGS       — optional JSON array of extra args for Results MCP

Conductor memory (SQLite):
  MAYA_MEMORY_ENABLED         — set to 0 to disable save-to-memory (default: 1)
                              — also enables public/alpha mode: client credentials only
                                and sequential fulltext (independent of Team 2)

Site access (public hosting):
  MAYA_SITE_ACCESS_CODE       — shared access code; when set, /api/* requires login
  MAYA_SITE_AUTH_SECRET       — signs session cookies; required in public mode (32+ random chars)
  MAYA_SITE_AUTH_TTL_SEC      — session cookie lifetime in seconds (default: 604800)

  MAYA_ALLOW_INSECURE_OPEN_ACCESS — set to 1 to run without a code although others can connect
  MAYA_ALLOWED_HOSTS          — host names answered to (default: localhost + IPs locally, any in public)
  MAYA_LLM_BASE_URL_ALLOWLIST — https base URLs visitors may choose in public mode (default: none)

Sessions and uploads:
  MAYA_SESSION_TTL_MIN        — idle lifetime of runs, results, uploads (default: 120 public, 1440 local)
  MAYA_SESSION_MAX_AGE_HOURS  — absolute lifetime (default: 24)
  MAYA_MAX_CONCURRENT_RUNS    — runs in progress at once (default: 4)
  MAYA_MAX_OPEN_SESSIONS      — sessions kept in memory (default: 50)
  MAYA_MAX_UPLOAD_PDF_MB / _PDF_PAGES / _TEXT_CHARS — per-PDF limits (default: 25 / 500 / 2000000)
  MAYA_MAX_UPLOADS_PER_SESSION — PDFs per run (default: 10)

Rate limits (public hosting backstop; single worker):
  MAYA_TRUSTED_PROXY_HOPS     — proxies that append to X-Forwarded-For (default: 0 = ignore header)
  MAYA_RL_LOGIN_FAILURES_PER_HOUR — wrong access codes from all IPs together (default: 100)
  MAYA_RL_UPLOAD_PER_HOUR     — max PDF uploads per IP (default: 60)
  MAYA_RATE_LIMIT_ENABLED     — 1/0; default on in public mode (memory off), off locally
  MAYA_RL_START_PER_HOUR      — max POST /api/conductor/start per IP (default: 8)
  MAYA_RL_LOGIN_PER_HOUR      — max POST /api/auth/login per IP (default: 30)
  MAYA_RL_PROBE_PER_HOUR      — max settings connection tests per IP (default: 40)
  MAYA_RL_API_PER_MINUTE      — max other /api/* calls per IP (default: 180)
  MAYA_MEMORY_PATH            — SQLite file path (default: ./data/maya_memory.sqlite)
  MAYA_MEMORY_RETRIEVE_LIMIT  — max prior records per retrieve (default: 5)
  MAYA_MEMORY_COMPACT_TOP_N   — top papers kept in compact storage (default: 5)

LLM context (stay below gateway hard limit, e.g. 64000 tokens):
  MAYA_LLM_HARD_INPUT_TOKENS  — gateway hard cap (default: 63000; typical limit 64000)
  MAYA_LLM_MAX_INPUT_TOKENS   — soft input cap (default: same as hard cap)
  MAYA_CHARS_PER_TOKEN        — chars/token estimate for budgeting (default: 2.85)
  MAYA_RESEARCHER_FULLTEXT_UNLIMITED — skip MCP/per-section fetch caps (default: 1); long PDFs use multiple Researcher LLM passes
  MAYA_MAX_FULLTEXT_LLM_CHARS   — cap when unlimited is off (default: 48000)
  MAYA_MAX_SECTION_CHARS      — per-section cap when unlimited is off (default: 12000)
  MAYA_FULLTEXT_BODY_MAX_CHARS — MCP PDF body cap when unlimited is off (default: 120000)
  MAYA_GRADER_WORKERS           — parallel Grader agents (default: 6; independent of search tasks)
  MAYA_SCORER_WORKERS           — parallel Scorer agents (default: 6)
  MAYA_GRADER_ABSTRACT_CHARS    — abstract per paper in Grader (default: 1000)
  MAYA_GRADER_BATCH_SIZE        — papers per Grader LLM call (default: 12)
  MAYA_GRADER_MODE              — deprecated; use GUI research settings (data/research_settings.json)
  MAYA_SCORER_ABSTRACT_CHARS    — abstract per paper in Scorer (default: 1200)
  MAYA_SCORER_BATCH_SIZE        — papers per Scorer LLM call (default: 12)
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from urllib.parse import urlsplit

from maya.safe_errors import PublicError


def _load_dotenv() -> None:
    """
    Load ``.env`` from the project root (folder that contains pyproject.toml).

    Existing environment variables are not overwritten.
    """

    try:
        from dotenv import load_dotenv
    except ImportError:
        return

    # src/maya/config.py -> project root is three levels up from src/maya
    project_root = Path(__file__).resolve().parents[2]
    env_file = project_root / ".env"
    if env_file.is_file():
        load_dotenv(env_file, override=False)


_load_dotenv()


def _parse_positive_int(env_name: str, default: int) -> int:
    """
    Read a positive integer from the environment.

    If the value is missing or invalid, return ``default``.
    """

    raw = os.environ.get(env_name)
    if raw is None or not str(raw).strip():
        return default
    try:
        value = int(str(raw).strip())
    except ValueError:
        # Bad env value — fall back so the app still starts.
        return default
    if value < 1:
        return default
    return value


def _emptyish_env(value: str | None) -> bool:
    """True if the value means “not set” (empty, null, none)."""

    if value is None:
        return True
    stripped = str(value).strip()
    return stripped.lower() in ("", "null", "none")


def _clean_setting(value: object) -> str:
    return "" if _emptyish_env(None if value is None else str(value)) else str(value).strip()


def get_openai_model_name() -> str:
    """
    Return the OpenAI chat model name to use.

    Prefers the active per-run credential bundle (concurrent users), then env.
    """

    active = _active_llm_settings()
    if active and str(active.get("model") or "").strip():
        return str(active["model"]).strip()
    return os.environ.get("OPENAI_MODEL", "gpt-4o-mini")


def get_openai_base_url() -> str | None:
    """
    Optional custom API base URL (OpenAI-compatible servers).

    Prefers the active per-run credential bundle, then ``OPENAI_BASE_URL`` /
    ``OPENAI_API_BASE``.
    """

    active = _active_llm_settings()
    if active is not None:
        raw = active.get("base_url")
        if _emptyish_env(raw if raw is None else str(raw)):
            return None
        return str(raw).strip().rstrip("/")
    if client_credentials_only():
        return None
    raw = os.environ.get("OPENAI_BASE_URL") or os.environ.get("OPENAI_API_BASE")
    if _emptyish_env(raw):
        return None
    return str(raw).strip().rstrip("/")


def get_openai_api_key() -> str | None:
    """
    API key for the LLM, or ``None`` if not required.

    Prefers the active per-run credential bundle so concurrent visitors never
    share keys through process environment. Empty / placeholder → ``None``.
    """

    active = _active_llm_settings()
    if active is not None:
        raw = active.get("api_key")
        if _emptyish_env(raw if raw is None else str(raw)):
            return None
        key = str(raw).strip()
        if "placeholder" in key.lower():
            return None
        return key

    # Public hosting never lends a server key to a visitor.
    if client_credentials_only():
        return None

    raw = os.environ.get("OPENAI_API_KEY")
    if _emptyish_env(raw):
        return None
    key = str(raw).strip()
    if "placeholder" in key.lower():
        return None
    return key


def _active_llm_settings() -> dict | None:
    try:
        from maya.conductor.run_credentials import get_active_llm_settings

        return get_active_llm_settings()
    except Exception:
        return None


def get_llm_seed() -> int | None:
    """
    Optional integer seed for deterministic LLM sampling (``MAYA_LLM_SEED``).

    Returns ``None`` when unset or non-integer, leaving sampling unseeded.
    """

    raw = os.environ.get("MAYA_LLM_SEED")
    if _emptyish_env(raw):
        return None
    try:
        return int(str(raw).strip())
    except (TypeError, ValueError):
        return None


def get_llm_request_timeout_sec() -> float:
    """
    Per-request timeout for run-time LLM calls (``MAYA_LLM_REQUEST_TIMEOUT_SEC``).

    Bounds every chat completion so a slow/unreachable endpoint surfaces as a
    clear failure instead of hanging the run indefinitely (default: 180s).
    """

    raw = os.environ.get("MAYA_LLM_REQUEST_TIMEOUT_SEC", "180").strip()
    try:
        return max(15.0, min(600.0, float(raw)))
    except ValueError:
        return 180.0


def get_llm_max_retries() -> int:
    """Max automatic retries for run-time LLM calls (``MAYA_LLM_MAX_RETRIES``, default 2)."""

    raw = os.environ.get("MAYA_LLM_MAX_RETRIES", "2").strip()
    try:
        return max(0, min(5, int(raw)))
    except ValueError:
        return 2


OPENAI_OFFICIAL_BASE_URL = "https://api.openai.com/v1"


def normalize_base_url(url: str) -> str:
    """Canonical ``scheme://host[:port]/path`` for comparing base URLs."""

    raw = (url or "").strip()
    if not raw:
        return ""
    try:
        parts = urlsplit(raw)
        port = parts.port
    except ValueError:
        return ""
    host = (parts.hostname or "").lower()
    if not host or parts.username or parts.password or parts.query or parts.fragment:
        return ""
    scheme = parts.scheme.lower()
    if port and port != {"https": 443, "http": 80}.get(scheme):
        host = f"{host}:{port}"
    return f"{scheme}://{host}{parts.path.rstrip('/')}"


def get_llm_base_url_allowlist() -> list[str]:
    """
    Base URLs visitors may choose in public mode (``MAYA_LLM_BASE_URL_ALLOWLIST``).

    Comma-separated, https only; other entries are ignored.
    """

    raw = os.environ.get("MAYA_LLM_BASE_URL_ALLOWLIST") or ""
    urls = (normalize_base_url(item) for item in raw.split(","))
    return [url for url in urls if url.startswith("https://")]


def is_allowed_public_base_url(url: str) -> bool:
    """True when ``url`` is empty (official API) or on the operator allow-list."""

    if not (url or "").strip():
        return True
    normalized = normalize_base_url(url)
    return bool(normalized) and normalized in get_llm_base_url_allowlist()


def build_chat_openai_kwargs(settings: dict | None = None) -> dict[str, object]:
    """
    Keyword arguments for ``langchain_openai.ChatOpenAI``.

    Uses ``settings`` when given, else the active run credentials, else (local mode
    only) the environment. A custom base URL without a key gets
    ``OPENAI_API_KEY_DUMMY`` (many local gateways still expect a non-empty string).

    The key and base URL are always passed explicitly when they come from a
    visitor: ``ChatOpenAI`` silently falls back to ``OPENAI_API_KEY`` and
    ``OPENAI_BASE_URL`` for anything missing.
    """

    public = client_credentials_only()
    explicit = settings if settings is not None else _active_llm_settings()
    if explicit is None and public:
        raise PublicError("Language model settings are required — add yours in Settings.")

    if explicit is not None:
        model = str(explicit.get("model") or "").strip() or get_openai_model_name()
        base_url = _clean_setting(explicit.get("base_url")).rstrip("/") or None
        api_key = _clean_setting(explicit.get("api_key")) or None
        if api_key and "placeholder" in api_key.lower():
            api_key = None
        if public and base_url and not is_allowed_public_base_url(base_url):
            raise PublicError("This site does not allow a custom language model base URL.")
        if not base_url:
            if not api_key:
                raise PublicError("An API key is required for the language model.")
            base_url = OPENAI_OFFICIAL_BASE_URL
    else:
        model = get_openai_model_name()
        base_url = get_openai_base_url()
        api_key = get_openai_api_key()

    kwargs: dict[str, object] = {
        "model": model,
        "temperature": 0,
    }
    seed = get_llm_seed()
    if seed is not None:
        # Reproducibility: OpenAI honours ``seed``; gateways that don't simply
        # ignore it, so this is safe to always pass when configured.
        kwargs["seed"] = seed
    if base_url:
        kwargs["base_url"] = base_url

    if api_key is not None:
        kwargs["api_key"] = api_key
    elif base_url:
        # Custom gateway: never pass api_key=None — LangChain then disables sync
        # invoke() and raises "Sync client is not available".
        dummy = os.environ.get("OPENAI_API_KEY_DUMMY")
        if not _emptyish_env(dummy):
            kwargs["api_key"] = str(dummy).strip()
        else:
            kwargs["api_key"] = "not-needed"

    # Bound every run-time call so a slow/unreachable endpoint fails fast instead
    # of hanging the whole run (e.g. report generation after scoring).
    kwargs["timeout"] = get_llm_request_timeout_sec()
    kwargs["max_retries"] = get_llm_max_retries()

    return kwargs


def make_chat_model():
    """
    Build the default chat model for Team 1 agents.

    Returns:
        A configured ``ChatOpenAI`` instance.
    """

    from langchain_openai import ChatOpenAI

    return ChatOpenAI(**build_chat_openai_kwargs())


def get_max_search_tasks() -> int:
    """Max parallel variant-focused Searcher tasks (Research Manager cap)."""

    return _parse_positive_int("MAYA_MAX_SEARCH_TASKS", 6)


def get_broad_tag_search_task_count() -> int:
    """Extra broad Searcher tasks using tag vocabulary only (beyond variant tasks)."""

    return _parse_positive_int("MAYA_BROAD_TAG_SEARCH_TASKS", 3)


def get_broad_tag_search_max_terms() -> int:
    """Max keywords in each broad tag search query."""

    return _parse_positive_int("MAYA_BROAD_TAG_SEARCH_TERMS", 5)


def get_recall_search_task_count() -> int:
    """Extra recall archetype Searcher tasks (beyond variant and broad tasks)."""

    return _parse_positive_int("MAYA_RECALL_SEARCH_TASKS", 3)


def get_recall_search_results_limit() -> int:
    """Max papers per recall-oriented SearchTask (SLR, GenAI, broad)."""

    return _parse_positive_int("MAYA_RECALL_SEARCH_LIMIT", 75)


def get_deep_search_max_tasks() -> int:
    """Cap total deep-search reference lookup tasks per run."""

    return _parse_positive_int("MAYA_DEEP_SEARCH_MAX_TASKS", 15)


def get_deep_search_max_parents() -> int:
    """Max hub (review/SLR) parent papers used for deep search."""

    return _parse_positive_int("MAYA_DEEP_SEARCH_MAX_PARENTS", 5)


def get_deep_search_ref_search_limit() -> int:
    """Max papers resolved per deep-search reference task."""

    return _parse_positive_int("MAYA_DEEP_SEARCH_REF_LIMIT", 3)


def get_min_relevance_score_for_handoff() -> float:
    """
    Minimum Team 1 relevance score for ``ResearchReport.papers`` / G3 offer list.

    Strict mode uses the GUI score cutoff; other modes use ``MAYA_MIN_RELEVANCE_SCORE``.
    """

    from maya.conductor.research_settings import get_min_relevance_score_for_handoff as _gui

    return _gui()


def get_max_search_query_chars() -> int:
    """Max characters sent to MCP ``search_papers`` (avoids huge arXiv AND queries)."""

    return _parse_positive_int("MAYA_MAX_SEARCH_QUERY_CHARS", 320)


def get_max_search_terms_per_task() -> int:
    """Max distinct keywords combined into one SearchTask query."""

    return _parse_positive_int("MAYA_MAX_SEARCH_TERMS_PER_TASK", 6)


def get_search_anchor_tag_count() -> int:
    """Tags included on every Searcher to keep scope focused (anchor tags)."""

    return _parse_positive_int("MAYA_SEARCH_ANCHOR_TAGS", 3)


def get_search_angle_tags_per_task() -> int:
    """Extra tags per Searcher beyond anchors (rotated per variant)."""

    return _parse_positive_int("MAYA_SEARCH_ANGLE_TAGS_PER_TASK", 2)


def get_rm_llm_search_plan_enabled() -> bool:
    """Use LLM Research Manager to plan queries and anchor/angle tags."""

    raw = os.environ.get("MAYA_RM_LLM_SEARCH_PLAN", "true").strip().lower()
    return raw in ("1", "true", "yes", "on")


def get_max_results_per_task() -> int:
    """Max papers requested per SearchTask (GUI setting overrides ``MAYA_MAX_RESULTS_PER_TASK``)."""

    try:
        from maya.conductor.research_settings import get_max_results_per_searcher

        return get_max_results_per_searcher()
    except Exception:
        return _parse_positive_int("MAYA_MAX_RESULTS_PER_TASK", 20)


def get_mcp_tool_search() -> str:
    """MCP tool name for literature search."""

    return os.environ.get("MAYA_MCP_TOOL_SEARCH", "search_papers").strip() or "search_papers"


def get_mcp_tool_get_by_doi() -> str:
    """MCP tool name for fetching a paper by DOI."""

    default = "get_paper_by_doi"
    return os.environ.get("MAYA_MCP_TOOL_GET_BY_DOI", default).strip() or default


def get_mcp_command() -> str | None:
    """
    Command to launch the academic papers MCP server.

    Returns None if not configured yet (Phase 3 will require this for live search).
    """

    raw = os.environ.get("MAYA_MCP_COMMAND")
    if raw is None or not str(raw).strip():
        return None
    return str(raw).strip()


def get_mcp_read_timeout_sec() -> float:
    """
    Max seconds to wait for one MCP tool response (Research team search).

    Should exceed ``ARXIV_MAX_FETCH_SEC`` plus subprocess overhead (~15s).
    """

    raw = os.environ.get("MAYA_MCP_READ_TIMEOUT_SEC", "150").strip()
    try:
        return max(30.0, float(raw))
    except ValueError:
        return 150.0


def get_arxiv_429_cooldown_sec() -> float:
    """Matches ``maya-papers`` ``ARXIV_429_COOLDOWN_SEC`` for MCP client retries."""

    raw = os.environ.get("ARXIV_429_COOLDOWN_SEC", "30").strip()
    try:
        return max(10.0, float(raw))
    except ValueError:
        return 30.0


def get_semantic_scholar_429_cooldown_sec() -> float:
    """Matches ``maya-papers`` ``SEMANTIC_SCHOLAR_429_COOLDOWN_SEC`` for MCP retries."""

    raw = os.environ.get("SEMANTIC_SCHOLAR_429_COOLDOWN_SEC", "20").strip()
    try:
        return max(5.0, float(raw))
    except ValueError:
        return 20.0


def get_mcp_args() -> list[str]:
    """
    Extra arguments for the MCP server command.

    Reads ``MAYA_MCP_ARGS`` as a JSON array of strings, e.g. '["--port", "8080"]'.
    """

    raw = os.environ.get("MAYA_MCP_ARGS")
    if raw is None or not str(raw).strip():
        return []
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return []
    if not isinstance(parsed, list):
        return []
    return [str(item) for item in parsed]


def get_max_analysis_tasks() -> int:
    """Max parallel Researcher tasks (Results Manager cap)."""

    return _parse_positive_int("MAYA_MAX_ANALYSIS_TASKS", 10)


def get_max_papers_to_analyze() -> int | None:
    """
    Max papers shown at G3 (offer list cap).

    Returns ``None`` when ``MAYA_MAX_PAPERS_TO_ANALYZE`` is ``0`` (unlimited).
    """

    raw = os.environ.get("MAYA_MAX_PAPERS_TO_ANALYZE")
    if raw is None or not str(raw).strip():
        return 12
    try:
        value = int(str(raw).strip())
    except ValueError:
        return 12
    if value < 0:
        return 12
    if value == 0:
        return None
    return value


def get_g3_max_paper_selection() -> int | None:
    """
    Max papers the user may select at G3.

    Follows ``MAYA_MAX_PAPERS_TO_ANALYZE`` (``0`` = unlimited).
    """

    return get_max_papers_to_analyze()


def is_team2_enabled() -> bool:
    """
    When false, G3 paper analysis is disabled.

    Controlled by ``MAYA_TEAM2_ENABLED`` (default on). Independent of
    ``MAYA_MEMORY_ENABLED`` so public deploys can keep Team 2 while memory save is off.
    """

    raw = os.environ.get("MAYA_TEAM2_ENABLED", "1").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def client_credentials_only() -> bool:
    """
    Public/alpha hosting: LLM and database credentials stay in the user's browser.

    The shared server must not read, write, or expose user secrets.
    Tied to ``MAYA_MEMORY_ENABLED=0`` (public deploy default).
    """

    return not is_memory_enabled()


def alpha_sequential_fulltext() -> bool:
    """
    When True (public/alpha build), Team 2 analyzes one full PDF at a time and
    drops extracted text from graph state before loading the next paper.

    Tied to ``MAYA_MEMORY_ENABLED=0`` (public deploy default), not Team 2 enablement.
    """

    return not is_memory_enabled()


def get_max_papers_per_task() -> int:
    """Papers per Researcher task before merging batches (default 1 = one paper each)."""

    return _parse_positive_int("MAYA_MAX_PAPERS_PER_TASK", 1)


def get_mcp_tool_fulltext() -> str:
    """MCP tool name for fetching full paper text."""

    default = "get_paper_fulltext"
    return os.environ.get("MAYA_MCP_TOOL_FULLTEXT", default).strip() or default


def researcher_fulltext_unlimited() -> bool:
    """
    When True (default), Team 2 Researcher receives full extracted PDF text.

    Set ``MAYA_RESEARCHER_FULLTEXT_UNLIMITED=0`` to restore character caps.
    """

    raw = os.environ.get("MAYA_RESEARCHER_FULLTEXT_UNLIMITED", "1").strip().lower()
    return raw not in ("0", "false", "no", "off")


def get_max_section_chars() -> int | None:
    """Max characters per paper section after fetch; ``None`` when unlimited."""

    if researcher_fulltext_unlimited():
        return None
    return _parse_positive_int("MAYA_MAX_SECTION_CHARS", 12000)


def get_results_mcp_command() -> str | None:
    """
    Optional MCP server command override for Team 2.

    Falls back to ``MAYA_MCP_COMMAND`` when unset.
    """

    raw = os.environ.get("MAYA_RESULTS_MCP_COMMAND")
    if raw is not None and str(raw).strip():
        return str(raw).strip()
    return get_mcp_command()


def get_results_mcp_args() -> list[str]:
    """
    Extra MCP args for Team 2.

    Uses ``MAYA_RESULTS_MCP_ARGS`` when set, else ``MAYA_MCP_ARGS``.
    """

    raw = os.environ.get("MAYA_RESULTS_MCP_ARGS")
    if raw is None or not str(raw).strip():
        return get_mcp_args()
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return get_mcp_args()
    if not isinstance(parsed, list):
        return get_mcp_args()
    return [str(item) for item in parsed]


def _project_root() -> Path:
    """Project root (directory containing ``pyproject.toml``)."""

    return Path(__file__).resolve().parents[2]


def get_memory_db_path() -> Path:
    """
    Path to the SQLite memory database file.

    Reads ``MAYA_MEMORY_PATH``; default is ``<project>/data/maya_memory.sqlite``.
    """

    raw = os.environ.get("MAYA_MEMORY_PATH")
    if raw is not None and str(raw).strip():
        return Path(str(raw).strip())
    return _project_root() / "data" / "maya_memory.sqlite"


def get_memory_retrieve_limit() -> int:
    """Max memory records returned by ``retrieve_memory`` per thread."""

    return _parse_positive_int("MAYA_MEMORY_RETRIEVE_LIMIT", 5)


def get_memory_compact_top_n() -> int:
    """Number of top papers retained when ``storage_mode`` is ``compact``."""

    return _parse_positive_int("MAYA_MEMORY_COMPACT_TOP_N", 5)


def is_memory_enabled() -> bool:
    """When false, Conductor skips memory retrieve/store and G_confirm."""

    raw = os.environ.get("MAYA_MEMORY_ENABLED", "1").strip().lower()
    return raw not in ("0", "false", "no", "off")


def get_grader_worker_count() -> int:
    """Parallel Grader LangGraph workers (shard count)."""

    return _parse_positive_int("MAYA_GRADER_WORKERS", 6)


def get_scorer_worker_count() -> int:
    """Parallel Scorer LangGraph workers (shard count)."""

    return _parse_positive_int("MAYA_SCORER_WORKERS", 6)


def get_grader_abstract_chars() -> int:
    return _parse_positive_int("MAYA_GRADER_ABSTRACT_CHARS", 1000)


def get_grader_mode() -> str:
    """Literature search filtering mode (GUI: ``data/research_settings.json``)."""

    from maya.conductor.research_settings import get_grader_mode as _gui

    return _gui()


def get_grader_batch_size() -> int:
    return _parse_positive_int("MAYA_GRADER_BATCH_SIZE", 12)


def get_scorer_abstract_chars() -> int:
    return _parse_positive_int("MAYA_SCORER_ABSTRACT_CHARS", 1200)


def get_scorer_batch_size() -> int:
    return _parse_positive_int("MAYA_SCORER_BATCH_SIZE", 12)
