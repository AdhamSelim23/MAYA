export default function ProgressBar({
  label,
  hint,
  done = 0,
  total = 0,
  indeterminate = false,
}) {
  const safeTotal = Math.max(0, Number(total) || 0);
  const safeDone = Math.max(0, Number(done) || 0);
  const pct =
    safeTotal > 0 ? Math.min(100, Math.round((safeDone / safeTotal) * 100)) : 0;

  return (
    <div className="maya-progress-block">
      <div className="maya-progress-header">
        <span className="maya-progress-label">{label}</span>
        {hint ? <span className="maya-progress-hint">{hint}</span> : null}
      </div>
      <div
        className={`maya-progress-track${indeterminate ? " maya-progress-track--indeterminate" : ""}`}
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={safeTotal || 100}
        aria-valuenow={indeterminate ? undefined : safeDone}
        aria-label={label}
      >
        <div
          className="maya-progress-fill"
          style={indeterminate ? undefined : { width: `${pct}%` }}
        />
      </div>
    </div>
  );
}
