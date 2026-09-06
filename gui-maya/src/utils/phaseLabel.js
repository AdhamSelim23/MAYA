import { GATE_TITLES, PLAN_STEP_LABELS } from "../constants.js";

export function describePhase(response) {
  const step = response?.step || response?.phase || "unknown";
  const progress = response?.progress || {};

  if (step === "g1") return "Confirming search plan…";
  if (step === "g2") return "Preparing relevance scoring form…";
  if (step === "g3") return "Preparing paper selection…";
  if (step === "g_confirm") return "Preparing memory save step…";
  if (step === "done") return "Run finished";
  if (step === "failed") return "Run failed";

  if (response?.phase === "planning") {
    return "Building your research plan…";
  }
  if (response?.phase === "team1") {
    if (progress.agent_label) {
      return progress.detail
        ? `${progress.agent_label} — ${progress.detail}`
        : progress.agent_label;
    }
    return "Literature search & scoring in progress…";
  }
  if (response?.phase === "team2") {
    if (progress.agent_label) {
      return progress.detail
        ? `${progress.agent_label} — ${progress.detail}`
        : progress.agent_label;
    }
    return "Full-text analysis & draft in progress…";
  }

  return GATE_TITLES[step] || PLAN_STEP_LABELS[step] || `Processing (${step})…`;
}

export function phaseLoadingTitle(response) {
  const phase = response?.phase;
  if (phase === "planning") return "Building macro plan";
  if (phase === "team1") return "Starting literature search";
  if (phase === "team2") return "Starting analysis phase";
  return "Preparing next phase";
}
