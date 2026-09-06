/**
 * Elapsed seconds for the search timer (matches conductor run_timing).
 */
export function searchElapsedSeconds(display) {
  if (!display?.search_started_at) return null;
  const elapsed = Number(display.search_elapsed_sec);
  if (Number.isFinite(elapsed)) return Math.max(0, elapsed);
  const started = Number(display.search_started_at);
  if (!Number.isFinite(started)) return null;
  return Math.max(0, Date.now() / 1000 - started);
}

export function isSearchTimerLive(display) {
  if (!display?.search_started_at) return false;
  if (display?.phase !== 'team1') return false;
  return Boolean(display?.search_timer_running);
}
