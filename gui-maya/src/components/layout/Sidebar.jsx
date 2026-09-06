import { useTheme } from "../../hooks/useTheme.jsx";

export default function Sidebar({
  onOpenSettings,
  onOpenMcp,
  showCancelRun,
  onCancelRun,
  llmReady = false,
  databaseReady = false,
}) {
  const { theme, toggleTheme } = useTheme();

  return (
    <aside className="maya-sidebar">
      <div className="maya-sidebar-top">
        <img src="/brand/icon.png" alt="MAYA" className="maya-sidebar-icon" />
      </div>
      <div className="maya-sidebar-bottom">
        <button
          type="button"
          className="maya-icon-btn"
          onClick={toggleTheme}
          title={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
          aria-label="Toggle theme"
        >
          {theme === "dark" ? (
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
              <circle cx="12" cy="12" r="4" />
              <path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M4.93 19.07l1.41-1.41M17.66 6.34l1.41-1.41" />
            </svg>
          ) : (
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
              <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z" />
            </svg>
          )}
        </button>
        <button
          type="button"
          className="maya-icon-btn"
          data-tutorial="sidebar-settings"
          onClick={onOpenSettings}
          title={llmReady ? "Settings — language model ready" : "Settings"}
          aria-label="Settings"
        >
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <line x1="4" y1="6" x2="20" y2="6" />
            <circle cx="8" cy="6" r="2" fill="currentColor" stroke="none" />
            <line x1="4" y1="12" x2="20" y2="12" />
            <circle cx="16" cy="12" r="2" fill="currentColor" stroke="none" />
            <line x1="4" y1="18" x2="20" y2="18" />
            <circle cx="10" cy="18" r="2" fill="currentColor" stroke="none" />
          </svg>
          {llmReady ? (
            <span className="maya-icon-ready" aria-hidden="true" />
          ) : null}
        </button>
        <button
          type="button"
          className="maya-icon-btn"
          data-tutorial="sidebar-database"
          onClick={onOpenMcp}
          title={databaseReady ? "MCP databases — server ready" : "MCP databases"}
          aria-label="MCP databases"
        >
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <ellipse cx="12" cy="5" rx="9" ry="3" />
            <path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5" />
            <path d="M3 12c0 1.66 4 3 9 3s9-1.34 9-3" />
          </svg>
          {databaseReady ? (
            <span className="maya-icon-ready" aria-hidden="true" />
          ) : null}
        </button>
        {showCancelRun ? (
          <button
            type="button"
            className="maya-icon-btn maya-sidebar-cancel"
            onClick={onCancelRun}
            title="Cancel run"
            aria-label="Cancel run"
          >
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5">
              <path d="M18 6L6 18M6 6l12 12" strokeLinecap="round" />
            </svg>
          </button>
        ) : null}
      </div>
    </aside>
  );
}
