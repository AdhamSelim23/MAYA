function statusLabel(status) {
  if (status === "completed") return "Done";
  if (status === "running") return "Searching";
  return "Queued";
}

export default function SearchMissionsPanel({ missions, tutorialTarget }) {
  if (!missions?.length) {
    return null;
  }

  return (
    <div className="maya-search-missions">
      <div
        className="maya-search-missions-bounds"
        {...(tutorialTarget ? { "data-tutorial": tutorialTarget } : {})}
      >
        <h3 className="maya-search-missions-title">Searcher missions</h3>
        <ul className="maya-search-missions-list">
          {missions.map((m) => {
            const status = m.status || "pending";
            const anchor = (m.anchor_tag_labels || []).join(", ");
            const angle = (m.angle_tag_labels || []).join(", ");
            const tags = (m.tag_labels || []).join(", ");
            return (
              <li
                key={m.task_id}
                className={`maya-search-mission maya-search-mission--${status}`}
              >
                <div className="maya-search-mission-header">
                  <span className="maya-search-mission-id">{m.task_id}</span>
                  <span className={`maya-search-mission-status maya-search-mission-status--${status}`}>
                    {statusLabel(status)}
                    {status === "completed" && (m.papers_found ?? 0) >= 0
                      ? ` · ${m.papers_found} paper(s)`
                      : null}
                  </span>
                </div>
                {m.variant_label ? (
                  <p className="maya-search-mission-variant">
                    <strong>Interpretation:</strong> {m.variant_label}
                  </p>
                ) : null}
                {m.goal ? <p className="maya-search-mission-goal">{m.goal}</p> : null}
                {anchor ? (
                  <p className="maya-search-mission-tags maya-hint">
                    <strong>Always (all searchers):</strong> {anchor}
                  </p>
                ) : null}
                {angle ? (
                  <p className="maya-search-mission-tags maya-hint">
                    <strong>This searcher:</strong> {angle}
                  </p>
                ) : null}
                {!angle && tags ? (
                  <p className="maya-search-mission-tags maya-hint">
                    <strong>Tags:</strong> {tags}
                  </p>
                ) : null}
                {m.query ? (
                  <p className="maya-search-mission-query maya-hint">
                    <strong>Query:</strong> <code>{m.query}</code>
                  </p>
                ) : null}
              </li>
            );
          })}
        </ul>
      </div>
    </div>
  );
}
