import ContentPanel from "../components/layout/ContentPanel.jsx";
import { HeaderBrand, ContinueFooter } from "../components/layout/SessionMeta.jsx";
import AgentProgressPanel from "../components/run/AgentProgressPanel.jsx";
import Team2Stopwatch from "../components/run/Team2Stopwatch.jsx";
import { describePhase } from "../utils/phaseLabel.js";
import { PLAN_STEP_LABELS } from "../constants.js";

export default function RunningPage({
  progress,
  jobRunning,
  jobError,
  response,
  macroPlan,
  resultsReport,
  tutorialMode = false,
  threadId,
  model,
  database,
}) {
  const steps = macroPlan?.steps || [];
  const partialResults =
    (resultsReport?.ranked_papers?.length ?? 0) > 0 ||
    (resultsReport?.paper_views?.length ?? 0) > 0;
  const team2Active =
    response?.phase === "team2" || progress?.team === "team2";

  return (
    <div className="maya-screen">
      <HeaderBrand />
      <div className="maya-page-layout">
        <ContentPanel
          title="Agents running"
          badge={partialResults ? "Results updating" : describePhase(response)}
          headerAside={
            team2Active && !tutorialMode ? (
              <Team2Stopwatch display={response} active={jobRunning} />
            ) : null
          }
        >
          {steps.length > 0 ? (
            <div className="maya-run-plan-strip">
              {steps.map((step) => (
                <div key={step.step_id} className="maya-run-plan-chip">
                  <span className={`maya-plan-dot ${step.status || "pending"}`} />
                  <span>{PLAN_STEP_LABELS[step.step_id] || step.step_id}</span>
                </div>
              ))}
            </div>
          ) : null}

          <div data-tutorial="agent-progress">
          <AgentProgressPanel
            progress={progress}
            jobRunning={jobRunning}
            jobError={jobError}
          />
          </div>

          {partialResults ? (
            <div className="maya-run-partial-hint">
              <p className="maya-hint">
                Papers are appearing as analysis completes. Open the full results view when
                the run finishes.
              </p>
              <ul className="maya-run-partial-list">
                {(resultsReport?.ranked_papers || []).slice(0, 5).map((row) => (
                  <li key={row.candidate_id}>
                    #{row.rank} {row.title}
                    {row.highlight_count != null ? ` · ${row.highlight_count} highlights` : ""}
                  </li>
                ))}
              </ul>
            </div>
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
