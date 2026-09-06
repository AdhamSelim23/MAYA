/**
 * Elapsed seconds for Team 2 stopwatch (matches conductor run_timing).
 */
export function team2ElapsedSeconds(display) {
  if (!display?.team2_started_at) return null;
  const phase = display.phase;
  if (phase === 'done' || phase === 'failed') {
    const run = Number(display.run_elapsed_sec);
    if (Number.isFinite(run)) return Math.max(0, run);
  }
  const resultsFrozen = Number(display.results_team_elapsed_sec);
  if (Number.isFinite(resultsFrozen)) return Math.max(0, resultsFrozen);
  if (phase === 'team2') {
    const started = Number(display.team2_started_at);
    if (Number.isFinite(started)) {
      return Math.max(0, Date.now() / 1000 - started);
    }
  }
  const fromApi = Number(display.team2_elapsed_sec);
  if (Number.isFinite(fromApi)) return Math.max(0, fromApi);
  const started = Number(display.team2_started_at);
  if (!Number.isFinite(started)) return null;
  return Math.max(0, Date.now() / 1000 - started);
}

export function isResultsTeamTimerLive(display) {
  if (!display?.team2_started_at) return false;
  if (display?.phase !== 'team2') return false;
  return !Number.isFinite(Number(display.results_team_elapsed_sec));
}

export function formatElapsedMinutesSeconds(totalSeconds) {
  const total = Math.max(0, Math.floor(Number(totalSeconds) || 0));
  const minutes = Math.floor(total / 60);
  const seconds = total % 60;
  return `${minutes}m ${seconds}s`;
}
