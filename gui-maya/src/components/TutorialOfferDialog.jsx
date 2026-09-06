export default function TutorialOfferDialog({ open, onStartTutorial, onClose }) {
  if (!open) return null;

  return (
    <div className="maya-dialog-overlay" role="presentation" onClick={onClose}>
      <div
        className="maya-dialog maya-tutorial-offer-dialog"
        role="dialog"
        aria-labelledby="maya-tutorial-offer-title"
        aria-describedby="maya-tutorial-offer-desc"
        onClick={(e) => e.stopPropagation()}
      >
        <h2 id="maya-tutorial-offer-title">Run tutorial mode?</h2>
        <p id="maya-tutorial-offer-desc" className="maya-tutorial-offer-lead">
          Walk through a complete MAYA tutorial run on <strong>AI in education</strong> — with no
          LLM or database needed.
        </p>
        <p className="maya-tutorial-offer-note">
          Live research (outside tutorial) uses <strong>your</strong> API key — you pay provider
          token costs. Public Alpha does not save runs to shared memory.
        </p>
        <div className="maya-dialog-actions">
          <button type="button" className="maya-btn-ghost" onClick={onClose}>
            Not now
          </button>
          <button type="button" className="maya-btn-primary" onClick={onStartTutorial}>
            Start tutorial
          </button>
        </div>
      </div>
    </div>
  );
}
