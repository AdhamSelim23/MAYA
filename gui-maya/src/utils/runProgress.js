/**
 * Resolve grader/scorer progress for progress bars.
 * Prefer live LLM batch counts; fall back to parallel agent shards when batches stay at 0.
 */

export function getGraderProgress(progress = {}) {
  const batchesTotal = progress.grader_batches_total ?? 0;
  const batchesDone = progress.grader_batches_done ?? 0;
  const agentTotal = progress.grader_count ?? 0;
  const agentsDone = progress.graders_completed ?? 0;

  if (batchesTotal > 0 && batchesDone > 0) {
    return {
      done: batchesDone,
      total: batchesTotal,
      hint: `${batchesDone} of ${batchesTotal} LLM batches`,
      indeterminate: false,
    };
  }

  if (agentTotal > 0 && (agentsDone > 0 || batchesTotal === 0)) {
    return {
      done: agentsDone,
      total: agentTotal,
      hint: `${agentsDone} of ${agentTotal} grader${agentTotal !== 1 ? 's' : ''} finished`,
      indeterminate: agentsDone === 0 && agentTotal > 0,
    };
  }

  if (batchesTotal > 0) {
    return {
      done: batchesDone,
      total: batchesTotal,
      hint: `${batchesDone} of ${batchesTotal} LLM batches`,
      indeterminate: true,
    };
  }

  return { done: 0, total: 0, hint: null, indeterminate: true };
}

export function getScorerProgress(progress = {}) {
  const batchesTotal = progress.scorer_batches_total ?? 0;
  const batchesDone = progress.scorer_batches_done ?? 0;
  const agentTotal = progress.scorer_count ?? 0;
  const agentsDone = progress.scorers_completed ?? 0;

  if (batchesTotal > 0 && batchesDone > 0) {
    return {
      done: batchesDone,
      total: batchesTotal,
      hint: `${batchesDone} of ${batchesTotal} LLM batches`,
      indeterminate: false,
    };
  }

  if (agentTotal > 0 && (agentsDone > 0 || batchesTotal === 0)) {
    return {
      done: agentsDone,
      total: agentTotal,
      hint: `${agentsDone} of ${agentTotal} scorer${agentTotal !== 1 ? 's' : ''} finished`,
      indeterminate: agentsDone === 0 && agentTotal > 0,
    };
  }

  if (batchesTotal > 0) {
    return {
      done: batchesDone,
      total: batchesTotal,
      hint: `${batchesDone} of ${batchesTotal} LLM batches`,
      indeterminate: true,
    };
  }

  return { done: 0, total: 0, hint: null, indeterminate: false };
}
