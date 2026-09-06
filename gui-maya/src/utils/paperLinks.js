const SOURCE_LINK_CONFIG = {
  openalex: { label: "Open in OpenAlex" },
  arxiv: { label: "Open on arXiv" },
  semantic_scholar: { label: "Open in Semantic Scholar" },
};

export function arxivAbsUrl(candidate) {
  if (!candidate) return null;

  const url = (candidate.url || "").trim();
  if (/arxiv\.org\/abs\//i.test(url)) {
    return url.split("?")[0].split("#")[0];
  }
  if (/arxiv\.org\/pdf\//i.test(url)) {
    const match = url.match(/arxiv\.org\/pdf\/([^/?#]+)/i);
    if (match) {
      const id = match[1].replace(/\.pdf$/i, "");
      return `https://arxiv.org/abs/${id}`;
    }
  }

  const raw = (candidate.raw_source_id || "").trim();
  if (/^\d{4}\.\d{4,5}(v\d+)?$/i.test(raw)) {
    return `https://arxiv.org/abs/${raw.split("v")[0]}`;
  }
  if (raw && !raw.includes("/")) {
    return `https://arxiv.org/abs/${raw}`;
  }

  return null;
}

function parseOpenAlexWorkId(candidate) {
  if (!candidate) return null;

  const raw = (candidate.raw_source_id || "").trim();
  if (/^openalex:/i.test(raw)) {
    const id = raw.replace(/^openalex:/i, "").trim();
    if (/^W\d+/i.test(id)) return id;
  }
  if (/^W\d+/i.test(raw)) return raw;

  const url = (candidate.url || "").trim();
  const fromUrl = url.match(/openalex\.org\/(W\d+)/i);
  if (fromUrl) return fromUrl[1];

  return null;
}

export function openalexWorkUrl(candidate) {
  if (!candidate) return null;

  const workId = parseOpenAlexWorkId(candidate);
  if (workId) {
    return `https://openalex.org/${workId}`;
  }

  const doi = formatDoi(candidate.doi);
  if (doi) {
    return `https://openalex.org/works/https://doi.org/${encodeURIComponent(doi)}`;
  }

  return null;
}

export function semanticScholarPaperUrl(candidate) {
  if (!candidate) return null;

  const raw = (candidate.raw_source_id || "").trim();
  if (/^s2:/i.test(raw)) {
    const id = raw.replace(/^s2:/i, "").trim();
    if (id) return `https://www.semanticscholar.org/paper/${id}`;
  }

  const url = (candidate.url || "").trim();
  if (/semanticscholar\.org\/paper\//i.test(url)) {
    return url.split("?")[0].split("#")[0];
  }

  return null;
}

function resolveSourceUrl(candidate, sourceKey) {
  switch (sourceKey) {
    case "openalex":
      return openalexWorkUrl(candidate);
    case "semantic_scholar":
      return semanticScholarPaperUrl(candidate);
    case "arxiv":
    default:
      return arxivAbsUrl(candidate);
  }
}

/** Primary external link for a paper, based on its source database. */
export function resolveSourceLink(candidate, activeSource) {
  if (!candidate) return null;

  const sourceDb = (candidate.source_db || "").trim().toLowerCase();
  if (sourceDb === "user_upload") return null;

  const active = (activeSource || "").trim().toLowerCase();
  const sourceKey =
    sourceDb && SOURCE_LINK_CONFIG[sourceDb]
      ? sourceDb
      : active && SOURCE_LINK_CONFIG[active]
        ? active
        : "arxiv";

  const href = resolveSourceUrl(candidate, sourceKey);
  if (!href) return null;

  return {
    href,
    label: SOURCE_LINK_CONFIG[sourceKey].label,
    source: sourceKey,
  };
}

export function formatDoi(doi) {
  if (!doi) return null;
  return String(doi)
    .trim()
    .replace(/^https?:\/\/(dx\.)?doi\.org\//i, "")
    .replace(/^doi:/i, "");
}

export function doiUrl(doi) {
  const cleaned = formatDoi(doi);
  return cleaned ? `https://doi.org/${cleaned}` : null;
}

/** Build a ScoredPaper-shaped object from a retrieved_papers entry (for G3 reinstate). */
export function entryToScoredPaper(entry) {
  const score = entry.relevance_score;
  return {
    candidate: entry.candidate,
    relevance_score: score != null ? Number(score) : 0,
    criterion_scores: {},
    tag_ids: entry.candidate?.tag_ids || [],
    extracted: {},
    scorer_rationale:
      entry.scorer_rationale || entry.grader_reason || "Reinstated after grader reject",
  };
}

export function filterRejectedEntries(retrievedPapers) {
  return (retrievedPapers || []).filter((e) => e.grader_decision === "reject");
}

export function formatRelevanceScore(score) {
  if (score === null || score === undefined || score === "") return "—";
  const n = Number(score);
  if (Number.isNaN(n)) return "—";
  return Math.min(1, Math.max(0, n)).toFixed(3);
}

export function isDeepSearchPaper(paper) {
  const candidate = paper?.candidate;
  if (!candidate) return false;
  return Boolean(
    candidate.deep_search_source_title ||
      (candidate.found_by_task_id && String(candidate.found_by_task_id).startsWith("ds_")),
  );
}

export function stripTitleMarkup(title) {
  if (!title) return "";
  return String(title)
    .replace(/<[^>]*>/g, "")
    .replace(/\s+/g, " ")
    .trim();
}

export function deepSearchSourceTitle(paper) {
  return stripTitleMarkup(paper?.candidate?.deep_search_source_title || "");
}

export function deepSearchParentCitationCount(paper) {
  const raw = paper?.candidate?.deep_search_parent_citation_count;
  if (raw === null || raw === undefined || raw === "") return null;
  const n = Number(raw);
  return Number.isFinite(n) ? Math.max(0, Math.trunc(n)) : null;
}

export function deepSearchParentInfluential(paper) {
  return Boolean(paper?.candidate?.deep_search_parent_influential);
}

export function formatDeepSearchParentCitation(count, { influential = false } = {}) {
  if (count === null || count === undefined) {
    return influential ? "influential reference in that paper" : null;
  }
  const n = Number(count);
  if (!Number.isFinite(n)) {
    return influential ? "influential reference in that paper" : null;
  }
  const times = Math.max(0, Math.trunc(n));
  if (times === 0) {
    return influential ? "influential reference in that paper" : null;
  }
  const label = times === 1 ? "time" : "times";
  return `cited ${times} ${label} in that paper`;
}
