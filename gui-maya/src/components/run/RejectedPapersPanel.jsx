import PaperLinks from './PaperLinks.jsx';
import { entryToScoredPaper } from '../../utils/paperLinks.js';

export default function RejectedPapersPanel({
  rejectedEntries = [],
  reinstatedIds = [],
  activeSource,
  onAccept,
  onUnaccept,
  readOnly = false,
  title = 'Rejected papers',
}) {
  if (!rejectedEntries.length) {
    return null;
  }

  const pending = rejectedEntries.filter((e) => !reinstatedIds.includes(e.candidate?.candidate_id));
  const reinstated = rejectedEntries.filter((e) =>
    reinstatedIds.includes(e.candidate?.candidate_id)
  );

  return (
    <div className="maya-rejected-papers">
      <h2 className="maya-rejected-papers-title">{title}</h2>
      <p className="maya-hint">
        These papers were screened out by the grader. You can reinstate them for analysis.
      </p>

      {pending.length > 0 ? (
        <ul className="maya-rejected-paper-list">
          {pending.map((entry) => {
            const c = entry.candidate || {};
            return (
              <li key={c.candidate_id} className="maya-rejected-paper-item">
                <div className="maya-rejected-paper-main">
                  <strong>{c.title || c.candidate_id}</strong>
                  <PaperLinks
                    candidate={c}
                    activeSource={activeSource}
                    className="maya-paper-links-compact"
                  />
                  <p className="maya-rejected-reason">
                    <strong>Reason:</strong> {entry.grader_reason || '—'}
                  </p>
                </div>
                {!readOnly && onAccept ? (
                  <button
                    type="button"
                    className="maya-btn-secondary"
                    onClick={() => onAccept(entry, entryToScoredPaper(entry))}
                  >
                    Accept paper
                  </button>
                ) : null}
              </li>
            );
          })}
        </ul>
      ) : null}

      {reinstated.length > 0 ? (
        <>
          <h3 className="maya-reinstated-heading">Reinstated by you</h3>
          <ul className="maya-rejected-paper-list maya-rejected-paper-list--reinstated">
            {reinstated.map((entry) => {
              const c = entry.candidate || {};
              return (
                <li
                  key={c.candidate_id}
                  className="maya-rejected-paper-item maya-rejected-paper-item--reinstated"
                >
                  <div className="maya-rejected-paper-main">
                    <strong>{c.title || c.candidate_id}</strong>
                    <PaperLinks
                      candidate={c}
                      activeSource={activeSource}
                      className="maya-paper-links-compact"
                    />
                  </div>
                  {!readOnly && onUnaccept ? (
                    <button
                      type="button"
                      className="maya-btn-ghost"
                      onClick={() => onUnaccept(c.candidate_id)}
                    >
                      Remove
                    </button>
                  ) : null}
                </li>
              );
            })}
          </ul>
        </>
      ) : null}

      {pending.length === 0 && reinstated.length === rejectedEntries.length ? (
        <p className="maya-hint">All rejected papers have been reinstated.</p>
      ) : null}
    </div>
  );
}
