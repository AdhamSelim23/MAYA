import { useMemo, useState } from 'react';
import { downloadPaperPdf } from '../../api.js';
import PaperLinks from './PaperLinks.jsx';
import { highlightAbsenceReason } from '../../utils/highlightAbsenceReason.js';
import { fulltextAccessLabel } from '../../utils/fulltextTag.js';

function sectionTitleFor(sections, sectionId) {
  if (!sectionId || !sections?.length) return null;
  const sec = sections.find((s) => s.section_id === sectionId);
  return sec?.title || sectionId;
}

function dedupePaperViews(paperViews) {
  const byId = new Map();
  for (const paper of paperViews || []) {
    const id = paper?.candidate_id;
    if (id && !byId.has(id)) {
      byId.set(id, paper);
    }
  }
  return [...byId.values()];
}

function canDownloadPdf(paper, uploadsAvailable) {
  if (!paper) return false;
  if (paper.fulltext_access === 'upload_missing') return false;
  // The server deletes uploaded PDFs when the run finishes.
  if (paper.fulltext_access === 'user_upload') return uploadsAvailable;
  if (paper.fulltext_access && paper.fulltext_access !== 'full_pdf') return false;
  return Boolean(paper.pdf_url);
}

export default function PaperHighlightsPanel({
  sessionId,
  paperViews,
  activeSource,
  tutorialMode = false,
  uploadsAvailable = false,
}) {
  const views = useMemo(() => dedupePaperViews(paperViews), [paperViews]);
  const [selectedId, setSelectedId] = useState(views[0]?.candidate_id || '');
  const [pdfBusy, setPdfBusy] = useState(false);
  const [pdfError, setPdfError] = useState('');

  const selected = useMemo(
    () => views.find((v) => v.candidate_id === selectedId) || views[0],
    [views, selectedId]
  );

  if (!views.length) {
    return (
      <p className="maya-hint">
        No highlight views for this run yet. Highlights appear after full-text analysis completes.
      </p>
    );
  }

  const pdfAvailable = !tutorialMode && sessionId && canDownloadPdf(selected, uploadsAvailable);
  const highlights = selected?.highlights || [];

  async function handlePdfDownload() {
    if (!sessionId || !selected?.candidate_id || pdfBusy) return;
    setPdfError('');
    setPdfBusy(true);
    try {
      await downloadPaperPdf(sessionId, selected.candidate_id, selected.title);
    } catch (err) {
      setPdfError(err instanceof Error ? err.message : String(err));
    } finally {
      setPdfBusy(false);
    }
  }

  return (
    <div className="maya-paper-reader">
      <aside className="maya-paper-reader-list">
        <h3>Papers</h3>
        <div className="maya-paper-reader-list-scroll">
          {views.map((paper) => (
            <button
              key={paper.candidate_id}
              type="button"
              className={
                paper.candidate_id === (selected?.candidate_id || '')
                  ? 'maya-paper-list-item active'
                  : 'maya-paper-list-item'
              }
              onClick={() => setSelectedId(paper.candidate_id)}
            >
              <span className="maya-paper-list-title">{paper.title}</span>
              <span className="maya-paper-list-meta">
                {(paper.highlights || []).length} highlights
                {(paper.highlights || []).length === 0 && highlightAbsenceReason(paper) ? (
                  <span className="maya-paper-list-zero-hl"> — see note</span>
                ) : null}
              </span>
            </button>
          ))}
        </div>
      </aside>

      {selected ? (
        <article className="maya-paper-reader-content">
          <header className="maya-paper-reader-header">
            <div className="maya-paper-reader-title-row">
              <div>
                <h3>{selected.title}</h3>
                <PaperLinks
                  candidate={{
                    candidate_id: selected.candidate_id,
                    title: selected.title,
                    doi: selected.doi,
                    url: selected.url,
                    source_db: selected.source_db,
                    raw_source_id: selected.raw_source_id,
                  }}
                  activeSource={activeSource}
                />
              </div>
              {fulltextAccessLabel(selected.fulltext_access) ? (
                <span className={`maya-paper-access-tag tag-${selected.fulltext_access}`}>
                  {fulltextAccessLabel(selected.fulltext_access)}
                </span>
              ) : null}
            </div>
            {pdfAvailable ? (
              <button
                type="button"
                className="maya-btn-secondary maya-paper-pdf-download"
                onClick={handlePdfDownload}
                disabled={pdfBusy}
              >
                {pdfBusy ? 'Preparing PDF…' : 'Download highlighted PDF'}
              </button>
            ) : selected?.fulltext_access === 'user_upload' && !tutorialMode ? (
              <p className="maya-hint maya-paper-pdf-unavailable">
                Your uploaded PDF was deleted from the server when the run finished.
              </p>
            ) : selected?.fulltext_access === 'abstract_only' ? (
              <p className="maya-hint maya-paper-pdf-unavailable">
                No open-access PDF is available for download (analysis used the abstract only).
              </p>
            ) : null}
            {pdfError ? <p className="maya-error maya-paper-pdf-error">{pdfError}</p> : null}
          </header>

          {selected.executive_summary ? (
            <div className="maya-paper-exec-summary">
              <strong>Summary</strong>
              <p>{selected.executive_summary}</p>
            </div>
          ) : null}

          {highlights.length === 0 ? (
            <div className="maya-no-highlights-notice">
              <strong>No highlights</strong>
              <p>{highlightAbsenceReason(selected)}</p>
            </div>
          ) : (
            <div className="maya-paper-highlights">
              {highlights.map((h) => {
                const sectionLabel = sectionTitleFor(selected.sections, h.section_id);
                return (
                  <section
                    key={h.highlight_id || `${h.section_id}-${h.quote?.slice(0, 32)}`}
                    className="maya-highlight-card"
                  >
                    {sectionLabel ? (
                      <span className="maya-highlight-section-label">{sectionLabel}</span>
                    ) : null}
                    <blockquote className="maya-highlight-quote">{h.quote}</blockquote>
                    {h.what_it_is ? (
                      <p className="maya-highlight-what">
                        <strong>What it is:</strong> {h.what_it_is}
                      </p>
                    ) : null}
                    {h.why_relevant ? (
                      <p className="maya-highlight-why">
                        <strong>Why relevant:</strong> {h.why_relevant}
                      </p>
                    ) : null}
                  </section>
                );
              })}
            </div>
          )}
        </article>
      ) : null}
    </div>
  );
}
