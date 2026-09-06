import PhaseBadge from "../ui/PhaseBadge.jsx";

export default function ContentPanel({ title, badge, headerAside, children }) {
  return (
    <div className="maya-panel">
      <header className="maya-panel-header">
        <div className="maya-panel-header-row">
          <h1>{title}</h1>
          {headerAside ? (
            <div className="maya-panel-header-aside">{headerAside}</div>
          ) : null}
        </div>
        {badge ? <PhaseBadge>{badge}</PhaseBadge> : null}
      </header>
      <div className="maya-panel-body">{children}</div>
    </div>
  );
}
