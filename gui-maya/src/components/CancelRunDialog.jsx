export default function CancelRunDialog({ open, onConfirm, onClose }) {
  if (!open) return null;

  return (
    <div className="maya-dialog-overlay" role="presentation" onClick={onClose}>
      <div
        className="maya-dialog maya-cancel-dialog"
        role="alertdialog"
        aria-labelledby="maya-cancel-title"
        aria-describedby="maya-cancel-desc"
        onClick={(e) => e.stopPropagation()}
      >
        <h2 id="maya-cancel-title">Cancel this run?</h2>
        <p id="maya-cancel-desc" className="maya-cancel-dialog-warning">
          This will stop your current research session and return to the start page.
          Progress on this run will be lost and cannot be recovered from this screen.
        </p>
        <p className="maya-hint">Are you sure you want to continue?</p>
        <div className="maya-dialog-actions">
          <button type="button" className="maya-btn-ghost" onClick={onClose}>
            Keep running
          </button>
          <button type="button" className="maya-btn-danger" onClick={onConfirm}>
            Yes, cancel run
          </button>
        </div>
      </div>
    </div>
  );
}
