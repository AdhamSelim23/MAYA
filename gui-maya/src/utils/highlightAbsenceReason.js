export function highlightAbsenceReason(paper) {
  if (!paper) return null;
  if ((paper.highlights || []).length > 0) return null;

  if (paper.no_highlights_reason) {
    return paper.no_highlights_reason;
  }

  const access = paper.fulltext_access;
  const detail = paper.error || paper.fetch_error || "";

  if (access === "pdf_download_failed") {
    return detail || "PDF could not be downloaded (no open-access PDF was found).";
  }
  if (access === "text_extraction_failed") {
    return detail || "PDF was downloaded but text could not be extracted.";
  }
  if (access === "abstract_only") {
    return (
      detail ||
      "Only the abstract was available; no highlight quotes matched the abstract text."
    );
  }
  if (paper.analysis_status === "failed") {
    return detail || "Full-text analysis failed for this paper.";
  }
  if (detail) return detail;

  return "No highlight passages were recorded for this paper.";
}
