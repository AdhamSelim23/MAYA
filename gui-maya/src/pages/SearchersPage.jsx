import { useEffect, useRef } from 'react';
import ContentPanel from '../components/layout/ContentPanel.jsx';
import { HeaderBrand, ContinueFooter } from '../components/layout/SessionMeta.jsx';
import ProgressBar from '../components/run/ProgressBar.jsx';
import SearchMissionsPanel from '../components/run/SearchMissionsPanel.jsx';
import SearchStopwatch from '../components/run/SearchStopwatch.jsx';
import { describePhase } from '../utils/phaseLabel.js';
import { getGraderProgress, getScorerProgress } from '../utils/runProgress.js';
import { PLAN_STEP_LABELS } from '../constants.js';

function SummaryStat({ label, value, hint }) {
  return (
    <div className="maya-searchers-stat">
      <span className="maya-searchers-stat-label">{label}</span>
      <span className="maya-searchers-stat-value">{value}</span>
      {hint ? <span className="maya-searchers-stat-hint">{hint}</span> : null}
    </div>
  );
}

export default function SearchersPage({
  progress,
  jobRunning,
  jobError,
  response,
  macroPlan,
  threadId,
  model,
  database,
  tutorialMode = false,
}) {
  const p = progress || {};
  const missions = p.search_missions || [];
  const searchers = p.searcher_count ?? missions.length ?? 0;
  const searchDone = p.search_tasks_completed ?? 0;
  const searchPlanned = p.search_tasks_planned ?? searchers;
  const papersRetrieved = p.papers_retrieved ?? 0;
  const papersAfterDedupe = p.papers_after_dedupe ?? 0;
  const searchComplete = searchPlanned > 0 && searchDone >= searchPlanned && papersAfterDedupe > 0;

  const graderCount = p.grader_count ?? 0;
  const showGraderBar =
    (p.grader_batches_total ?? 0) > 0 ||
    graderCount > 0 ||
    p.agent_id === 'grader' ||
    (p.papers_graded_kept ?? 0) > 0;

  const graderProgress = getGraderProgress(p);
  const scorerProgress = getScorerProgress(p);

  const showScoringBar =
    (p.scorer_batches_total ?? 0) > 0 ||
    (p.scorer_count ?? 0) > 0 ||
    p.agent_id === 'scorer' ||
    (p.papers_scored ?? 0) > 0;

  const steps = macroPlan?.steps || [];
  const badge = jobRunning ? 'Searching' : 'Research';

  const gradingRef = useRef(null);
  const scoringRef = useRef(null);
  const hasScrolledToGrading = useRef(false);
  const hasScrolledToScoring = useRef(false);

  useEffect(() => {
    if (tutorialMode || !showGraderBar || hasScrolledToGrading.current) return;
    hasScrolledToGrading.current = true;
    requestAnimationFrame(() => {
      gradingRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    });
  }, [showGraderBar, tutorialMode]);

  useEffect(() => {
    if (tutorialMode || !showScoringBar || hasScrolledToScoring.current) return;
    hasScrolledToScoring.current = true;
    requestAnimationFrame(() => {
      scoringRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    });
  }, [showScoringBar, tutorialMode]);

  return (
    <div className="maya-screen">
      <HeaderBrand />
      <div className="maya-page-layout">
        <ContentPanel
          title="Searchers"
          badge={badge}
          headerAside={
            !tutorialMode && response?.search_started_at != null ? (
              <SearchStopwatch display={response} active={jobRunning} />
            ) : null
          }
        >
          {steps.length > 0 ? (
            <div className="maya-run-plan-strip">
              {steps.map((step) => (
                <div key={step.step_id} className="maya-run-plan-chip">
                  <span className={`maya-plan-dot ${step.status || 'pending'}`} />
                  <span>{PLAN_STEP_LABELS[step.step_id] || step.step_id}</span>
                </div>
              ))}
            </div>
          ) : null}

          {jobError ? <p className="maya-error-inline">{jobError}</p> : null}

          <p className="maya-searchers-phase">{describePhase(response)}</p>

          <div className="maya-searchers-summary">
            <SummaryStat
              label="Searchers spawned"
              value={searchers}
              hint={
                searchPlanned > 0
                  ? `${searchDone} of ${searchPlanned} task${searchPlanned !== 1 ? 's' : ''} done`
                  : null
              }
            />
            <SummaryStat
              label="Papers found"
              value={papersRetrieved}
              hint={searchComplete ? 'Before deduplication' : 'Across all searchers'}
            />
            <SummaryStat
              label="After dedupe"
              value={papersAfterDedupe > 0 || searchComplete ? papersAfterDedupe : '—'}
              hint={
                papersAfterDedupe > 0
                  ? 'Unique candidates'
                  : searchDone > 0
                    ? 'Deduplicating…'
                    : 'Available after merge'
              }
            />
          </div>

          {searchPlanned > 0 ? (
            <ProgressBar
              label="Searcher tasks"
              done={searchDone}
              total={searchPlanned}
              hint={`${searchDone} of ${searchPlanned} complete`}
            />
          ) : null}

          {missions.length > 0 ? (
            <SearchMissionsPanel
              missions={missions}
              tutorialTarget={tutorialMode ? 'search-missions' : undefined}
            />
          ) : null}

          {showGraderBar ? (
            <div
              ref={gradingRef}
              className="maya-searchers-grading"
              data-tutorial="grader-progress"
            >
              <h3 className="maya-searchers-section-title">Grading</h3>
              <div className="maya-searchers-summary maya-searchers-summary--compact">
                <SummaryStat label="Grader agents" value={graderCount || '—'} />
                <SummaryStat
                  label="Kept after grading"
                  value={(p.papers_graded_kept ?? 0) > 0 ? p.papers_graded_kept : '—'}
                />
              </div>
              <ProgressBar
                label="Grader progress"
                done={graderProgress.done}
                total={graderProgress.total}
                hint={graderProgress.hint}
                indeterminate={graderProgress.indeterminate && jobRunning}
              />
            </div>
          ) : null}

          {showScoringBar ? (
            <div
              ref={scoringRef}
              className="maya-searchers-scoring"
              data-tutorial="scorer-progress"
            >
              <h3 className="maya-searchers-section-title">Scoring</h3>
              <div className="maya-searchers-summary maya-searchers-summary--compact">
                <SummaryStat label="Scorer agents" value={p.scorer_count ?? 0} />
                <SummaryStat label="Papers scored" value={p.papers_scored ?? 0} />
              </div>
              {(p.scorer_batches_total ?? 0) > 0 || (p.scorer_count ?? 0) > 0 ? (
                <ProgressBar
                  label="Scorer progress"
                  done={scorerProgress.done}
                  total={scorerProgress.total}
                  hint={scorerProgress.hint}
                  indeterminate={scorerProgress.indeterminate && jobRunning}
                />
              ) : null}
            </div>
          ) : null}

          {p.agent_label ? (
            <p className="maya-hint maya-searchers-active">
              <strong>{p.agent_label}</strong>
              {p.detail ? <> — {p.detail}</> : null}
            </p>
          ) : null}

          {jobRunning ? (
            <p className="maya-hint maya-agent-hint">
              Status updates automatically. Large searches can take several minutes.
            </p>
          ) : null}
        </ContentPanel>
        <ContinueFooter
          threadId={threadId}
          model={model}
          database={database}
          disabled
          busyLabel="Working…"
        />
      </div>
    </div>
  );
}
