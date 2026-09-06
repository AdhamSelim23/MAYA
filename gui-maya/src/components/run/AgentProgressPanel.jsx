import SearchMissionsPanel from "./SearchMissionsPanel.jsx";

function Stat({ label, value, hint }) {
  return (
    <div className="maya-agent-stat">
      <span className="maya-agent-stat-label">{label}</span>
      <span className="maya-agent-stat-value">{value}</span>
      {hint ? <span className="maya-agent-stat-hint">{hint}</span> : null}
    </div>
  );
}

export default function AgentProgressPanel({ progress, jobRunning, jobError }) {
  if (!progress && !jobRunning && !jobError) {
    return null;
  }

  const p = progress || {};
  const team = p.team || "conductor";
  const missions = p.search_missions || [];
  const showSearch =
    team === "team1" &&
    (missions.length > 0 ||
      p.searcher_count > 0 ||
      p.search_tasks_planned > 0 ||
      p.search_tasks_completed > 0 ||
      p.papers_retrieved > 0);
  const showAnalysis =
    team === "team2" && (p.analysis_tasks_planned > 0 || p.researchers_completed > 0);
  const showGrading =
    team === "team1" &&
    ((p.grader_count ?? 0) > 0 ||
      (p.grader_batches_total ?? 0) > 0 ||
      (p.papers_graded_kept ?? 0) > 0);
  const showScoring =
    team === "team1" &&
    ((p.scorer_count ?? 0) > 0 ||
      (p.scorer_batches_total ?? 0) > 0 ||
      (p.papers_scored ?? 0) > 0);

  const searchers = p.searcher_count ?? 0;
  const completed = p.search_tasks_completed ?? 0;
  const planned = p.search_tasks_planned ?? searchers;

  return (
    <div className="maya-agent-status" aria-live="polite">
      <div className="maya-agent-status-header">
        <h2>{jobRunning ? "Agents running" : "Last activity"}</h2>
        {jobRunning ? <span className="maya-pulse-dot" title="Working" /> : null}
      </div>

      {jobError ? <p className="maya-error-inline">{jobError}</p> : null}

      <p className="maya-agent-active">
        <strong>{p.agent_label || "Conductor"}</strong>
        {p.detail ? <span className="maya-agent-detail"> — {p.detail}</span> : null}
      </p>
      <p className="maya-hint maya-agent-team">Team: {team}</p>

      {missions.length > 0 ? <SearchMissionsPanel missions={missions} /> : null}

      {showSearch ? (
        <div className="maya-agent-stats-grid">
          <Stat
            label="Searcher agents"
            value={searchers}
            hint={
              planned > 0
                ? `${completed} of ${planned} task${planned !== 1 ? "s" : ""} done`
                : null
            }
          />
          <Stat label="Papers retrieved" value={p.papers_retrieved ?? 0} />
          {(p.papers_after_dedupe ?? 0) > 0 ? (
            <Stat label="After dedupe" value={p.papers_after_dedupe} />
          ) : null}
        </div>
      ) : null}

      {showGrading ? (
        <div className="maya-agent-stats-grid">
          <Stat
            label="Grader agents"
            value={p.grader_count ?? 0}
            hint={
              (p.grader_batches_total ?? 0) > 0
                ? `${p.grader_batches_done ?? 0} of ${p.grader_batches_total} LLM batches`
                : (p.graders_completed ?? 0) > 0
                  ? `${p.graders_completed} of ${p.grader_count} finished`
                  : null
            }
          />
          {(p.papers_graded_kept ?? 0) > 0 ? (
            <Stat label="Kept after grading" value={p.papers_graded_kept} />
          ) : null}
        </div>
      ) : null}

      {showScoring ? (
        <div className="maya-agent-stats-grid">
          <Stat
            label="Scorer agents"
            value={p.scorer_count ?? 0}
            hint={
              (p.scorer_batches_total ?? 0) > 0
                ? `${p.scorer_batches_done ?? 0} of ${p.scorer_batches_total} LLM batches`
                : (p.scorers_completed ?? 0) > 0
                  ? `${p.scorers_completed} of ${p.scorer_count} finished`
                  : null
            }
          />
          {(p.papers_scored ?? 0) > 0 ? (
            <Stat label="Scored" value={p.papers_scored} />
          ) : null}
        </div>
      ) : null}

      {showAnalysis ? (
        <div className="maya-agent-stats-grid">
          <Stat
            label="Analysis tasks"
            value={p.analysis_tasks_planned ?? 0}
            hint={
              (p.researchers_completed ?? 0) > 0
                ? `${p.researchers_completed} researcher(s) finished`
                : null
            }
          />
          {(p.papers_analyzed ?? 0) > 0 ? (
            <Stat label="Papers analyzed" value={p.papers_analyzed} />
          ) : null}
        </div>
      ) : null}

      {jobRunning ? (
        <p className="maya-hint maya-agent-hint">
          Status updates automatically. Large searches can take several minutes.
        </p>
      ) : null}
    </div>
  );
}
