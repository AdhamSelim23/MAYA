"""
Extract arXiv-friendly keywords from long natural-language search strings.
"""

from __future__ import annotations

import re

# Common filler in variant interpretations (not useful as arXiv AND terms).
_STOP = {
    "a",
    "an",
    "the",
    "and",
    "or",
    "for",
    "of",
    "to",
    "in",
    "on",
    "with",
    "by",
    "from",
    "at",
    "as",
    "is",
    "are",
    "be",
    "was",
    "were",
    "been",
    "this",
    "that",
    "it",
    "its",
    "their",
    "they",
    "we",
    "our",
    "can",
    "may",
    "into",
    "across",
    "between",
    "over",
    "under",
    "about",
    "through",
    "focuses",
    "focus",
    "focused",
    "studies",
    "study",
    "research",
    "researches",
    "investigates",
    "examines",
    "explores",
    "analyzing",
    "analysis",
    "proposing",
    "applying",
    "using",
    "based",
    "related",
    "towards",
    "toward",
    "within",
    "during",
    "while",
    "when",
    "where",
    "how",
    "what",
    "which",
    "also",
    "such",
    "than",
    "then",
    "these",
    "those",
    "both",
    "each",
    "other",
}

_LEADING_FILLER = re.compile(
    r"^\s*(?:"
    r"focus(?:es|ed)?|stud(?:y|ies)|research(?:es)?|investigat(?:e|es|ing)|"
    r"examin(?:e|es|ing)|explor(?:e|es|ing)|papers?\s+on|work\s+on"
    r")\s+on\s+",
    re.IGNORECASE,
)


def extract_search_keywords(text: str, *, max_terms: int = 6) -> list[str]:
    """
    Pull distinct keywords/acronyms from prose for ``build_arxiv_search_query``.

    Skips sentence openers like "Focuses on" so arXiv does not search ``all:Focuses``.
    """

    cleaned = _LEADING_FILLER.sub("", (text or "").strip())
    tokens: list[str] = []
    seen: set[str] = set()

    for raw in re.findall(r"[\w@][\w@.\-]*", cleaned):
        t = raw.strip().strip("-.")
        if not t:
            continue
        low = t.lower()
        if low in _STOP:
            continue
        # Keep short tokens if they look like acronyms / benchmarks.
        if len(t) < 3 and not any(c.isupper() for c in t):
            continue
        if len(t) == 3 and not t.isupper():
            continue
        if low in seen:
            continue
        seen.add(low)
        tokens.append(t)
        if len(tokens) >= max_terms:
            break

    return tokens


# Too broad alone; prefer pairing with a topic term or benchmark name.
_GENERIC = frozenset(
    {
        "llm",
        "gpt",
        "gpu",
        "cpu",
        "ai",
        "ml",
        "nlp",
        "llms",
        "chatgpt",
        "accuracy",
        "performance",
        "effectiveness",
        "correctness",
        "model",
        "models",
        "neural",
        "deep",
        "learning",
        "language",
        "code",
        "coding",
        "programming",
        "software",
        "generation",
        "generated",
        "dataset",
        "datasets",
        "benchmark",
        "benchmarks",
        "evaluation",
        "eval",
        "comparing",
        "comparison",
        "comparative",
        "measuring",
        "standard",
        "standards",
        "multiple",
        "across",
        "results",
        "paper",
        "papers",
        "study",
        "studies",
        "generative",
        "quantitative",
        "comparisons",
        "ranking",
        "rankings",
        "broader",
        "scope",
        "examining",
        "environmental",
        "impact",
        "methods",
        "focused",
        "variant",
        "emphasizing",
        "researchers",
        "measure",
    }
)

# Useful arXiv predicates for LLM systems / efficiency searches (kept by sanitize).
_TOPIC = frozenset(
    {
        "latency",
        "throughput",
        "inference",
        "quantization",
        "pruning",
        "flops",
        "distillation",
        "speculative",
        "benchmarking",
        "tokens",
        "token",
        "kv-cache",
        "energy",
        "carbon",
        "footprint",
        "power",
        "efficiency",
        "compression",
        "serving",
        "deployment",
        "hardware",
        "accelerator",
        "accelerators",
        "memory",
    }
)

# Too vague for ``all:`` — arXiv returns huge unrelated sets.
_VAGUE = frozenset(
    {
        "real-time",
        "realtime",
        "online",
        "time",
        "real",
    }
)

_BENCHMARK = frozenset(
    {
        "mbpp",
        "humaneval",
        "codex",
        "codebleu",
        "apps",
        "ds1000",
        "swe-bench",
        "swebench",
        "livecodebench",
        "repobench",
        "bigcodebench",
        "starcoder",
        "codellama",
        "deepseek",
    }
)

# Prose fragments from tag labels (not useful as arXiv ``all:`` terms).
_PROSE_FRAGMENT = re.compile(
    r"\b(?:papers?|systematically|evaluate|evaluation|versus|vs\.?|compare|"
    r"comparing|anthropic|openai|gemini|claude|requirements|consumption|"
    r"footprint|examining|emphasizing|broader|scope)\b",
    re.IGNORECASE,
)

_TOPIC_RE = re.compile(
    r"\b(latency|throughput|inference|quantization|pruning|FLOPs|distillation|"
    r"speculative|benchmarking|energy|carbon|footprint|efficiency|compression|"
    r"serving|hardware|accelerator|memory|power|consumption|tokens?)\b",
    re.IGNORECASE,
)

_BENCHMARK_RE = re.compile(
    r"\b(HumanEval|MBPP|BigCodeBench|CodeLlama|StarCoder|SWE-?Bench|"
    r"LiveCodeBench|HumanEval\+|DS-?1000|CodeBLEU|AlphaCode|Codex)\b",
    re.IGNORECASE,
)


def harvest_benchmark_terms(text: str) -> list[str]:
    """Pull known benchmark names from any combined search text."""

    found: list[str] = []
    seen: set[str] = set()
    for match in _BENCHMARK_RE.finditer(text or ""):
        name = match.group(1).replace(" ", "")
        key = name.lower().replace("-", "")
        if key in seen:
            continue
        seen.add(key)
        found.append(name)
    return found


def harvest_topic_terms(text: str) -> list[str]:
    """Pull LLM/systems topic tokens (latency, quantization, …) from prose."""

    found: list[str] = []
    seen: set[str] = set()
    for match in _TOPIC_RE.finditer(text or ""):
        name = match.group(1)
        key = name.lower().replace("-", "")
        if key in seen:
            continue
        seen.add(key)
        found.append(name)
    return found


def sanitize_arxiv_term(term: str) -> str | None:
    """
    Drop or shorten terms unsuitable for ``all:`` clauses.

    Returns None if the term should be skipped.
    """

    t = (term or "").strip()
    if not t or _PROSE_FRAGMENT.search(t):
        return None
    if len(t) > 40:
        t = t[:40].rsplit(" ", 1)[0].strip()
    words = t.split()
    if len(words) > 3:
        # Prefer acronyms / hyphenated tokens inside long labels.
        for w in words:
            if "-" in w or (len(w) <= 6 and any(c.isupper() for c in w)):
                return w
        return None
    low = t.lower().replace("-", "")
    if low in _VAGUE or t.lower() in _VAGUE:
        return None
    if low in _TOPIC or t.lower() in _TOPIC:
        return t
    if low in _GENERIC:
        return None
    return t


def _arxiv_all_clause(term: str) -> str:
    """Format one arXiv ``all:`` predicate (quote phrases with spaces)."""

    safe = term.replace('"', "").strip()
    if not safe:
        return "all:research"
    if " " in safe:
        return f'all:"{safe}"'
    return f"all:{safe}"


def _term_specificity(term: str) -> int:
    low = term.lower().replace("-", "")
    score = 0
    if low in _BENCHMARK or low in {b.replace("-", "") for b in _BENCHMARK}:
        score += 20
    if low in _TOPIC or low in {t.replace("-", "") for t in _TOPIC}:
        score += 10
    if "@" in term or "-" in term:
        score += 8
    if any(c.isdigit() for c in term):
        score += 4
    if len(term) >= 5 and term[:1].isupper():
        score += 3
    if low in _GENERIC:
        score -= 12
    return score


def compose_arxiv_search_query(terms: list[str]) -> str:
    """
    Build arXiv ``search_query`` from keyword tokens.

    arXiv requires spaced `` AND `` / `` OR `` — ``+AND+`` returns zero hits.
    Long AND chains are overly strict; prefer two specific terms or a short OR list.
    """

    cleaned = _sanitize_term_list(terms)
    return _compose_from_cleaned(cleaned)


def _sanitize_term_list(terms: list[str]) -> list[str]:
    cleaned: list[str] = []
    for raw in terms:
        t = sanitize_arxiv_term(str(raw).replace("+", " "))
        if t:
            cleaned.append(t)
    return cleaned


def compose_arxiv_search_query_for_task(
    *,
    angle_terms: list[str],
    background_terms: list[str],
) -> str:
    """
    Build a per-Searcher query: one distinctive angle term + one strong background term.

    Ensures parallel tasks differ when angle tags differ, while background terms
    (FLOPs, latency from the user prompt) can appear across tasks.
    """

    angle_clean = _sanitize_term_list(angle_terms)
    background_clean = _sanitize_term_list(background_terms)
    all_clean = _sanitize_term_list(angle_terms + background_terms)

    angle_ranked = sorted(angle_clean, key=_term_specificity, reverse=True)
    background_ranked = sorted(
        background_clean,
        key=_term_specificity,
        reverse=True,
    )
    all_ranked = sorted(all_clean, key=_term_specificity, reverse=True)

    primary = angle_ranked[0] if angle_ranked else None
    secondary = None
    if primary:
        for term in background_ranked:
            if term.lower() != primary.lower():
                secondary = term
                break
        if secondary is None:
            for term in all_ranked:
                if term.lower() != primary.lower():
                    secondary = term
                    break
    elif all_ranked:
        primary = all_ranked[0]
        for term in all_ranked[1:]:
            if term.lower() != primary.lower():
                secondary = term
                break

    if primary and secondary:
        return f"{_arxiv_all_clause(primary)} AND {_arxiv_all_clause(secondary)}"
    if primary:
        return _arxiv_all_clause(primary)
    return _compose_from_cleaned(all_clean)


def _compose_from_cleaned(cleaned: list[str]) -> str:
    if not cleaned:
        return "all:cs.CL"

    if len(cleaned) == 1:
        return _arxiv_all_clause(cleaned[0])

    ranked = sorted(cleaned, key=_term_specificity, reverse=True)
    specific = [t for t in ranked if _term_specificity(t) > 0]

    if len(cleaned) == 2:
        return f"{_arxiv_all_clause(ranked[0])} OR {_arxiv_all_clause(ranked[1])}"

    if len(specific) >= 2:
        return f"{_arxiv_all_clause(specific[0])} AND {_arxiv_all_clause(specific[1])}"

    if len(specific) == 1:
        other = next((t for t in ranked if t != specific[0]), None)
        if other and _term_specificity(other) > -8:
            return f"{_arxiv_all_clause(specific[0])} AND {_arxiv_all_clause(other)}"
        return _arxiv_all_clause(specific[0])

    non_generic = [t for t in ranked if t.lower() not in _GENERIC]
    if len(non_generic) >= 2:
        return f"{_arxiv_all_clause(non_generic[0])} AND {_arxiv_all_clause(non_generic[1])}"
    if len(non_generic) == 1:
        return _arxiv_all_clause(non_generic[0])

    return "all:cs.CL"
