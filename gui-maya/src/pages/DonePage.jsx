import { useEffect, useMemo, useState } from 'react';
import { downloadRunReportPdf, downloadTokenUsagePdf, getThreadMemoryStatus } from '../api.js';
import ContentPanel from '../components/layout/ContentPanel.jsx';
import ContinueButton from '../components/ui/ContinueButton.jsx';
import { HeaderBrand } from '../components/layout/SessionMeta.jsx';
import PaperHighlightsPanel from '../components/run/PaperHighlightsPanel.jsx';
import PaperLinks from '../components/run/PaperLinks.jsx';
import Team2Stopwatch from '../components/run/Team2Stopwatch.jsx';
import TokenUsagePanel from '../components/run/TokenUsagePanel.jsx';
import { highlightAbsenceReason } from '../utils/highlightAbsenceReason.js';
import { fulltextAccessLabel } from '../utils/fulltextTag.js';

const TABS = [
  { id: 'summary', label: 'Summary' },
  { id: 'results', label: 'Papers found' },
  { id: 'papers', label: 'Highlights' },
  { id: 'draft', label: 'Draft' },
  { id: 'tokens', label: 'Tokens' },
];

export default function DonePage({
  sessionId,
  runSummary,
  researchReport,
  resultsReport,
  tokenUsage,
  display,
  inProgress = false,
  memorySavePending = false,
  uploadsAvailable = false,
  memorySaved = false,
  memoryEnabled = true,
  saveBusy = false,
  saveThreadId = '',
  onSaveThreadIdChange,
  onSaveMemory,
  onNewRun,
  threadId,
  model,
  database,
  tutorialTab = null,
  tutorialMode = false,
}) {
  const [tab, setTab] = useState(
    tutorialTab || (inProgress && resultsReport?.ranked_papers?.length ? 'results' : 'summary')
  );
  const [threadUsedWarning, setThreadUsedWarning] = useState('');
  const [downloadBusy, setDownloadBusy] = useState(false);
  const [downloadError, setDownloadError] = useState('');

  async function handleDownload(download) {
    setDownloadError('');
    setDownloadBusy(true);
    try {
      await download(sessionId);
    } catch (err) {
      setDownloadError(err instanceof Error ? err.message : String(err));
    } finally {
      setDownloadBusy(false);
    }
  }

  useEffect(() => {
    if (tutorialTab) setTab(tutorialTab);
  }, [tutorialTab]);

  useEffect(() => {
    if (!memorySavePending || tutorialMode) {
      setThreadUsedWarning('');
      return undefined;
    }

    const id = (saveThreadId || '').trim();
    if (!id) {
      setThreadUsedWarning('');
      return undefined;
    }

    let cancelled = false;
    const timer = window.setTimeout(async () => {
      try {
        const status = await getThreadMemoryStatus(id);
        if (cancelled) return;
        if (status.used_before) {
          const count = status.record_count;
          setThreadUsedWarning(
            count === 1
              ? 'This thread id already has 1 saved run. This run will be added to that thread.'
              : `This thread id already has ${count} saved runs. This run will be added to that thread.`
          );
        } else {
          setThreadUsedWarning('');
        }
      } catch {
        if (!cancelled) setThreadUsedWarning('');
      }
    }, 350);

    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [memorySavePending, saveThreadId, tutorialMode]);

  const saveDisabled = saveBusy || !memoryEnabled || !(saveThreadId || '').trim();
  const showMemorySave = memorySavePending && memoryEnabled;

  const candidateById = useMemo(() => {
    const map = new Map();
    for (const entry of researchReport?.retrieved_papers || []) {
      const id = entry.candidate?.candidate_id;
      if (id) map.set(id, entry.candidate);
    }
    for (const p of researchReport?.papers || []) {
      const id = p.candidate?.candidate_id;
      if (id) map.set(id, p.candidate);
    }
    return map;
  }, [researchReport]);

  const rankedPapers = useMemo(() => {
    const byId = new Map();
    for (const row of resultsReport?.ranked_papers || []) {
      const id = row?.candidate_id;
      if (id && !byId.has(id)) {
        byId.set(id, row);
      }
    }
    return [...byId.values()].sort((a, b) => (a.rank || 0) - (b.rank || 0));
  }, [resultsReport?.ranked_papers]);

  const canDownloadReport = Boolean(
    !tutorialMode &&
    sessionId &&
    !inProgress &&
    (runSummary ||
      rankedPapers.length ||
      (resultsReport?.paper_views || []).length ||
      resultsReport?.draft_markdown)
  );

  const canDownloadTokenUsage = Boolean(!tutorialMode && sessionId && !inProgress);

  return (
    <div className="maya-screen">
      <HeaderBrand />
      <div className="maya-page-layout">
        <ContentPanel
          title={inProgress ? 'Results updating' : 'Run complete'}
          badge={inProgress ? 'Analyzing' : 'Done'}
          headerAside={
            !tutorialMode && display?.team2_started_at != null ? (
              <Team2Stopwatch
                display={display}
                active={inProgress || display?.job_running || display?.phase === 'await_g_confirm'}
              />
            ) : null
          }
        >
          {inProgress && resultsReport?.incremental ? (
            <p className="maya-hint maya-done-progress-hint">
              Showing papers as they finish analysis. The draft will update when all researchers
              complete.
            </p>
          ) : null}

          <div className="maya-done-panel-inner">
            <div className="maya-done-tabs" data-tutorial="done-tabs">
              {TABS.map(({ id, label }) => {
                const disabled =
                  (id === 'results' && !resultsReport) ||
                  (id === 'papers' && !(resultsReport?.paper_views || []).length) ||
                  (id === 'draft' && !resultsReport?.draft_markdown) ||
                  (id === 'summary' && !runSummary && !researchReport && !resultsReport) ||
                  (id === 'tokens' && !tokenUsage);
                return (
                  <button
                    key={id}
                    type="button"
                    className={tab === id ? 'active' : ''}
                    disabled={disabled}
                    onClick={() => setTab(id)}
                  >
                    {label}
                  </button>
                );
              })}
            </div>

            <div
              className={
                tab === 'papers'
                  ? 'maya-done-tab-body maya-done-tab-body--highlights'
                  : 'maya-done-tab-body'
              }
            >
              {tab === 'summary' && (
                <div className="maya-done-summary">
                  {runSummary ? (
                    <>
                      <p>
                        <strong>Memory saved:</strong> {runSummary.memory_stored ? 'Yes' : 'No'}
                      </p>
                      <p>
                        Research: {runSummary.research_status} · Results:{' '}
                        {runSummary.results_status} · Ranked: {runSummary.ranked_count}
                      </p>
                      {runSummary.notes ? <p className="maya-hint">{runSummary.notes}</p> : null}
                      {(runSummary.top_papers || []).length > 0 ? (
                        <>
                          <h3>Top papers</h3>
                          {(runSummary.top_papers || []).map((p, i) => (
                            <div key={i} className="maya-paper-row">
                              {p.title} (score {p.relevance_score})
                            </div>
                          ))}
                        </>
                      ) : null}
                    </>
                  ) : (
                    <p className="maya-hint">Summary will appear when the run finishes.</p>
                  )}
                  {researchReport ? (
                    <p className="maya-hint">
                      Research kept {(researchReport.papers || []).length} paper(s) after search and
                      scoring.
                    </p>
                  ) : null}
                </div>
              )}

              {tab === 'results' && resultsReport && (
                <div className="maya-done-results">
                  <p className="maya-hint">
                    <strong>Status:</strong> {resultsReport.status}
                    {rankedPapers.length ? ` · ${rankedPapers.length} ranked paper(s)` : ''}
                  </p>
                  {rankedPapers.map((row) => {
                    const accessTag = fulltextAccessLabel(row.fulltext_access);
                    const candidate = candidateById.get(row.candidate_id);
                    const zeroHlReason =
                      (row.highlight_count === 0 || row.highlight_count == null) &&
                      highlightAbsenceReason(row);
                    return (
                      <div key={row.candidate_id} className="maya-paper-row">
                        <div className="maya-paper-row-head">
                          <strong>
                            #{row.rank} {row.title}
                          </strong>
                          {accessTag ? (
                            <span className={`maya-paper-access-tag tag-${row.fulltext_access}`}>
                              {accessTag}
                            </span>
                          ) : null}
                        </div>
                        {candidate ? (
                          <PaperLinks
                            candidate={candidate}
                            activeSource={database}
                            className="maya-paper-links-compact"
                          />
                        ) : null}
                        {row.brief_descriptor ? (
                          <div className="maya-paper-row-desc">{row.brief_descriptor}</div>
                        ) : null}
                        {row.highlight_count != null ? (
                          <p className="maya-hint">{row.highlight_count} highlight(s)</p>
                        ) : null}
                        {zeroHlReason ? (
                          <p className="maya-no-highlights-inline">
                            <strong>No highlights:</strong> {zeroHlReason}
                          </p>
                        ) : null}
                      </div>
                    );
                  })}
                </div>
              )}

              {tab === 'papers' && (
                <div data-tutorial="done-highlights">
                  <PaperHighlightsPanel
                    sessionId={sessionId}
                    paperViews={resultsReport?.paper_views}
                    activeSource={database}
                    tutorialMode={tutorialMode}
                    uploadsAvailable={inProgress || memorySavePending || uploadsAvailable}
                  />
                </div>
              )}

              {tab === 'draft' && resultsReport?.draft_markdown ? (
                <div className="maya-draft-preview">{resultsReport.draft_markdown}</div>
              ) : null}

              {tab === 'tokens' && <TokenUsagePanel tokenUsage={tokenUsage} />}
            </div>
          </div>
        </ContentPanel>
        <div className="maya-page-footer" style={{ justifyContent: 'space-between' }}>
          <div className="maya-meta-box">
            {showMemorySave ? (
              <div className="maya-save-memory-thread" data-tutorial="memory-save-gate">
                <label htmlFor="maya-save-thread-id">Save under thread id</label>
                <input
                  id="maya-save-thread-id"
                  type="text"
                  value={saveThreadId}
                  onChange={(e) => onSaveThreadIdChange?.(e.target.value)}
                  disabled={saveBusy}
                  placeholder="Thread id for this memory"
                  maxLength={128}
                  autoComplete="off"
                />
                {threadUsedWarning ? (
                  <p className="maya-save-memory-thread-warning" role="status">
                    {threadUsedWarning}
                  </p>
                ) : null}
              </div>
            ) : (
              <p>
                Thread id:{' '}
                <span className="maya-meta-value">
                  {runSummary?.thread_id || display?.thread_id || threadId || '—'}
                </span>
              </p>
            )}
            <p>
              Database: <span className="maya-meta-value">{database || '—'}</span>
            </p>
            <p>
              Model: <span className="maya-meta-value">{model || '—'}</span>
            </p>
          </div>
          <div className="maya-done-footer-actions" data-tutorial="done-new-run">
            {downloadError ? <p className="maya-error">{downloadError}</p> : null}
            {canDownloadReport ? (
              <button
                type="button"
                className="maya-continue-btn maya-download-report-link"
                onClick={() => handleDownload(downloadRunReportPdf)}
                disabled={downloadBusy}
              >
                Download run report (PDF)
              </button>
            ) : null}
            {canDownloadTokenUsage ? (
              <button
                type="button"
                className="maya-continue-btn maya-download-report-link"
                onClick={() => handleDownload(downloadTokenUsagePdf)}
                disabled={downloadBusy}
              >
                Download token usage (PDF)
              </button>
            ) : null}
            {showMemorySave ? (
              <ContinueButton disabled={saveDisabled} onClick={onSaveMemory}>
                {saveBusy ? 'Saving…' : 'Save to memory'}
              </ContinueButton>
            ) : memorySaved ? (
              <span className="maya-done-memory-saved">Saved to memory</span>
            ) : !memoryEnabled && !inProgress ? (
              <span
                className="maya-done-save-disabled-wrap"
                title="Saving runs is disabled on this deployment"
              >
                <ContinueButton disabled>Save to memory</ContinueButton>
              </span>
            ) : null}
            {!inProgress ? (
              <ContinueButton disabled={saveBusy} onClick={onNewRun}>
                New research &gt;
              </ContinueButton>
            ) : (
              <ContinueButton disabled>Working…</ContinueButton>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
