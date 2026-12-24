import ContentPanel from '../components/layout/ContentPanel.jsx';
import { ContinueFooter, HeaderBrand } from '../components/layout/SessionMeta.jsx';
import PaperLinks from '../components/run/PaperLinks.jsx';
import RejectedPapersPanel from '../components/run/RejectedPapersPanel.jsx';
import {
  deepSearchParentCitationCount,
  deepSearchParentInfluential,
  deepSearchSourceTitle,
  formatDeepSearchParentCitation,
  stripTitleMarkup,
  formatRelevanceScore,
  isDeepSearchPaper,
} from '../utils/paperLinks.js';

function GradingStat({ label, value }) {
  return (
    <div className="maya-searchers-stat">
      <span className="maya-searchers-stat-label">{label}</span>
      <span className="maya-searchers-stat-value">{value}</span>
    </div>
  );
}

export default function SelectPapersPage({
  papersOffered,
  offeredCount = 0,
  acceptedCount,
  rejectedCount,
  rejectedPapers = [],
  reinstatedIds = [],
  onAcceptRejected,
  onUnacceptRejected,
  selectedIds,
  onTogglePaper,
  onSelectAll,
  onSelectNone,
  onOpenUpload,
  team2Disabled = false,
  busy,
  uploadBusy,
  onSubmit,
  threadId,
  model,
  database,
}) {
  return (
    <div className="maya-screen">
      <HeaderBrand />
      <form className="maya-page-layout" onSubmit={onSubmit}>
        <ContentPanel title="Select Papers" badge="Results Team · Analysis Phase">
          <div
            className="maya-searchers-summary maya-searchers-summary--compact"
            data-tutorial="g3-grading-summary"
          >
            <GradingStat label="Accepted" value={acceptedCount ?? papersOffered.length} />
            <GradingStat label="Rejected" value={rejectedCount ?? rejectedPapers.length} />
          </div>
          <p className="maya-hint">
            Choose papers for full-text analysis. You can also upload your own PDFs.
          </p>
          {offeredCount > 0 && offeredCount < acceptedCount ? (
            <p className="maya-hint">
              Showing the {offeredCount} highest-scoring of {acceptedCount} accepted papers.
            </p>
          ) : null}
          <div className="maya-inline-actions">
            <button type="button" className="maya-btn-secondary" onClick={onSelectAll}>
              Select all
            </button>
            <button type="button" className="maya-btn-ghost" onClick={onSelectNone}>
              Select none
            </button>
            <button
              type="button"
              className="maya-btn-secondary"
              onClick={onOpenUpload}
              disabled={busy || uploadBusy}
            >
              {uploadBusy ? 'Uploading…' : 'Add PDF…'}
            </button>
          </div>
          <ul className="maya-paper-select-list" data-tutorial="g3-papers">
            {papersOffered.map((p) => {
              const id = p.candidate?.candidate_id;
              const isUpload = p.candidate?.source_db === 'user_upload';
              const isDeepSearch = isDeepSearchPaper(p);
              const sourceTitle = deepSearchSourceTitle(p);
              const parentCitationCount = deepSearchParentCitationCount(p);
              const parentCitationLabel = formatDeepSearchParentCitation(parentCitationCount, {
                influential: deepSearchParentInfluential(p),
              });
              return (
                <li key={id} className="maya-variant-item">
                  <input
                    type="checkbox"
                    checked={selectedIds.includes(id)}
                    onChange={() => onTogglePaper(id)}
                  />
                  <div>
                    <strong>{stripTitleMarkup(p.candidate?.title) || id}</strong>
                    {isUpload ? <span className="maya-upload-badge">Your PDF</span> : null}
                    {isDeepSearch ? (
                      <span className="maya-deep-search-badge">Deep search</span>
                    ) : null}
                    <PaperLinks
                      candidate={p.candidate}
                      activeSource={database}
                      className="maya-paper-links-compact"
                    />
                    <p className="maya-hint" style={{ margin: '4px 0 0' }}>
                      {isUpload
                        ? p.scorer_rationale
                        : `Score: ${formatRelevanceScore(p.relevance_score)} — ${p.scorer_rationale}`}
                    </p>
                    {isDeepSearch && sourceTitle ? (
                      <p className="maya-hint maya-deep-search-source">
                        Referenced from: {sourceTitle}
                        {parentCitationLabel ? ` — ${parentCitationLabel}` : null}
                      </p>
                    ) : null}
                  </div>
                </li>
              );
            })}
          </ul>

          <RejectedPapersPanel
            rejectedEntries={rejectedPapers}
            reinstatedIds={reinstatedIds}
            activeSource={database}
            onAccept={onAcceptRejected}
            onUnaccept={onUnacceptRejected}
          />
        </ContentPanel>
        <ContinueFooter
          threadId={threadId}
          model={model}
          database={database}
          type="submit"
          disabled={team2Disabled || busy || uploadBusy || selectedIds.length === 0}
          busyLabel={team2Disabled ? 'Paper Analysis currently Unavailable' : 'Analyzing…'}
        />
      </form>
    </div>
  );
}
