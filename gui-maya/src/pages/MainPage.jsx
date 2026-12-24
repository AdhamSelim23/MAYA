import { useBrandTransition } from '../components/layout/BrandTransition.jsx';

const DEEP_SEARCH_TOOLTIP =
  'Deep search follows references most heavily cited within each accepted paper (not globally popular papers). This runs once per accepted paper after the first scoring pass.';

export default function MainPage({
  userPrompt,
  onPromptChange,
  threadId,
  onThreadChange,
  deepSearch,
  onDeepSearchChange,
  canStart,
  busy,
  onStart,
  onInfoClick,
  tutorialMode = false,
  modelConnected,
  databaseConnected,
  readinessIssues,
  clientCredentialsOnly = false,
}) {
  const deepSearchDisabled = busy || clientCredentialsOnly;
  const { mainAnchorRef } = useBrandTransition();

  function handleSubmit(e) {
    e.preventDefault();
    if (canStart) onStart(e);
  }

  return (
    <div className="maya-main-page">
      {!tutorialMode ? (
        <button
          type="button"
          className="maya-icon-btn maya-main-info"
          title="About MAYA & tutorial"
          aria-label="About MAYA and tutorial mode"
          onClick={onInfoClick}
        >
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75">
            <circle cx="12" cy="12" r="10" />
            <path d="M12 16v-4M12 8h.01" strokeLinecap="round" />
          </svg>
        </button>
      ) : null}

      <div className="maya-main-grid">
        <header className="maya-main-brand">
          <div ref={mainAnchorRef} className="maya-main-logo-spacer" aria-hidden="true" />
          <p className="maya-main-tagline">
            World&apos;s first collaborative AI architecture for academic literature search.
          </p>
          {tutorialMode ? <span className="maya-main-badge-tutorial">Tutorial mode</span> : null}
        </header>

        <form
          className="maya-main-search maya-search-card"
          data-tutorial="search-card"
          onSubmit={handleSubmit}
        >
          <div className="maya-search-input-wrap">
            <textarea
              value={userPrompt}
              onChange={(e) => onPromptChange(e.target.value)}
              placeholder="What would you like to research?"
              disabled={busy}
              rows={2}
            />
            <button
              type="submit"
              className="maya-search-submit"
              disabled={!canStart}
              aria-label="Start research"
            >
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5">
                <path d="M5 12h14M13 6l6 6-6 6" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
            </button>
          </div>
          <div className="maya-search-footer">
            <div className="maya-search-options">
              <div className="maya-thread-pill">
                <input
                  type="text"
                  value={clientCredentialsOnly ? '' : threadId}
                  onChange={(e) => onThreadChange(e.target.value)}
                  placeholder={
                    clientCredentialsOnly ? 'Thread id: automatic' : 'Thread id (optional)'
                  }
                  disabled={busy || clientCredentialsOnly}
                />
              </div>
              <label
                className={
                  'maya-deep-search-toggle' +
                  (clientCredentialsOnly ? ' maya-deep-search-toggle--disabled' : '')
                }
                data-tutorial="deep-search-toggle"
              >
                <input
                  type="checkbox"
                  checked={clientCredentialsOnly ? false : deepSearch}
                  onChange={(e) => {
                    if (deepSearchDisabled) return;
                    onDeepSearchChange(e.target.checked);
                  }}
                  disabled={deepSearchDisabled}
                />
                <span>Deep search</span>
                <span
                  className="maya-info-tip"
                  tabIndex={0}
                  aria-label={
                    clientCredentialsOnly
                      ? `${DEEP_SEARCH_TOOLTIP} Disabled for alpha.`
                      : DEEP_SEARCH_TOOLTIP
                  }
                >
                  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75">
                    <circle cx="12" cy="12" r="10" />
                    <path d="M12 16v-4M12 8h.01" strokeLinecap="round" />
                  </svg>
                  <span className="maya-info-tip-text" role="tooltip">
                    {clientCredentialsOnly
                      ? `${DEEP_SEARCH_TOOLTIP} Disabled for alpha.`
                      : DEEP_SEARCH_TOOLTIP}
                  </span>
                </span>
              </label>
            </div>
            <div className="maya-status-row">
              <span className="maya-status-item">
                <span
                  className={`maya-status-dot ${modelConnected ? '' : readinessIssues ? 'error' : 'off'}`}
                />
                Model {modelConnected ? 'Connected' : 'Not connected'}
              </span>
              <span className="maya-status-item">
                <span
                  className={`maya-status-dot ${databaseConnected ? '' : readinessIssues ? 'error' : 'off'}`}
                />
                Database {databaseConnected ? 'Connected' : 'Not connected'}
              </span>
            </div>
          </div>
        </form>
      </div>
      <span
        className="maya-main-alpha"
        title="Alpha 0.3.2 — you supply and pay for your own LLM API tokens. Runs are not saved to shared memory on the public host."
      >
        Alpha 0.3.2
      </span>
    </div>
  );
}
