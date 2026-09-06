/**
 * Messages for lost contact with the API during a run (often free-tier OOM).
 */

export function isLikelyHostDropError(err) {
  const status = Number(err?.status);
  if (status === 502 || status === 503 || status === 504) return true;
  const msg = String(err?.message || err || '');
  return /bad gateway|failed to fetch|networkerror|load failed|econnreset|connection|502|503|504/i.test(
    msg
  );
}

export function hostDropMessage({ phase = '', team = '' } = {}) {
  const duringTeam2 =
    String(phase).toLowerCase() === 'team2' || String(team).toLowerCase() === 'team2';
  if (duringTeam2) {
    return (
      'Lost contact with the server during full-text analysis. ' +
      'On free-tier hosts this often means the process ran out of memory and was restarted. ' +
      'Wait for the site to come back, then start a new run and select fewer papers at G3 ' +
      '(or lower MAYA_MAX_PAPERS_TO_ANALYZE).'
    );
  }
  return (
    'Lost contact with the server during the run. ' +
    'The host may have restarted (including out-of-memory kills on small plans). ' +
    'Wait a moment, then start a new research run.'
  );
}
