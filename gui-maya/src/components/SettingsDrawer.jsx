import { useEffect, useState } from 'react';
import { GRADER_MODE_OPTIONS } from '../constants.js';
import {
  getLlmSettings,
  getResearchSettings,
  saveLlmSettings,
  saveResearchSettings,
} from '../api.js';
import {
  loadClientLlmSettings,
  loadClientResearchSettings,
  saveClientLlmSettings,
  saveClientResearchSettings,
  storedKeyForBaseUrl,
} from '../utils/clientCredentials.js';
import {
  ensureNotificationPermission,
  notificationSupport,
  notificationsPrefEnabled,
  setNotificationsPref,
} from '../utils/browserNotifications.js';

export default function SettingsDrawer({
  open,
  onClose,
  onSaved,
  clientCredentialsOnly = false,
  baseUrlAllowlist = [],
}) {
  const [notifyPref, setNotifyPref] = useState(notificationsPrefEnabled());
  const [notifyPermission, setNotifyPermission] = useState(notificationSupport());
  const [llmForm, setLlmForm] = useState({ model: '', base_url: '', api_key: '' });
  const [llmKeySet, setLlmKeySet] = useState(false);
  const [llmLoading, setLlmLoading] = useState(false);
  const [llmSaving, setLlmSaving] = useState(false);
  const [llmError, setLlmError] = useState('');
  const [llmMessage, setLlmMessage] = useState('');
  const [researchRefsPerPaper, setResearchRefsPerPaper] = useState(2);
  const [searcherResultLimit, setSearcherResultLimit] = useState(10);
  const [graderMode, setGraderMode] = useState('balanced');
  const [strictScoreCutoffPct, setStrictScoreCutoffPct] = useState(35);
  const [researchLoading, setResearchLoading] = useState(false);
  const [researchSaving, setResearchSaving] = useState(false);
  const [researchError, setResearchError] = useState('');
  const [researchMessage, setResearchMessage] = useState('');

  useEffect(() => {
    if (!open) return;
    setNotifyPref(notificationsPrefEnabled());
    setNotifyPermission(notificationSupport());
    setLlmError('');
    setLlmMessage('');
    setResearchError('');
    setResearchMessage('');
    setLlmLoading(true);
    setResearchLoading(true);
    if (clientCredentialsOnly) {
      const stored = loadClientLlmSettings();
      setLlmForm({
        model: stored?.model || '',
        base_url: stored?.base_url || '',
        api_key: '',
      });
      setLlmKeySet(Boolean(stored?.api_key || stored?.connection_verified));
      setLlmLoading(false);
      const research = loadClientResearchSettings();
      setResearchRefsPerPaper(Number(research?.deep_search_refs_per_paper) || 2);
      setSearcherResultLimit(Number(research?.max_results_per_searcher) || 10);
      setGraderMode('balanced');
      setStrictScoreCutoffPct(Number(research?.strict_score_cutoff_pct) || 35);
      setResearchLoading(false);
      return;
    }
    getLlmSettings()
      .then((data) => {
        setLlmForm({
          model: data.model || '',
          base_url: data.base_url || '',
          api_key: '',
        });
        setLlmKeySet(Boolean(data.api_key_set));
      })
      .catch((err) => setLlmError(String(err.message || err)))
      .finally(() => setLlmLoading(false));
    getResearchSettings()
      .then((data) => {
        setResearchRefsPerPaper(Number(data.deep_search_refs_per_paper) || 2);
        setSearcherResultLimit(Number(data.max_results_per_searcher) || 10);
        setGraderMode(data.grader_mode || 'balanced');
        setStrictScoreCutoffPct(Number(data.strict_score_cutoff_pct) || 35);
      })
      .catch((err) => setResearchError(String(err.message || err)))
      .finally(() => setResearchLoading(false));
  }, [open, clientCredentialsOnly]);

  const baseUrlLocked = clientCredentialsOnly && baseUrlAllowlist.length === 0;

  async function handleEnableNotifications() {
    setNotificationsPref(true);
    setNotifyPref(true);
    const perm = await ensureNotificationPermission();
    setNotifyPermission(perm);
  }

  function handleDisableNotifications() {
    setNotificationsPref(false);
    setNotifyPref(false);
  }

  async function handleSaveLlm(e) {
    e.preventDefault();
    setLlmSaving(true);
    setLlmError('');
    setLlmMessage('');
    try {
      const baseUrl = llmForm.base_url.trim();
      const apiKeyForStorage = llmForm.api_key.trim() || storedKeyForBaseUrl(baseUrl);
      const saved = await saveLlmSettings({
        version: 1,
        model: llmForm.model.trim(),
        base_url: baseUrl,
        api_key: clientCredentialsOnly ? apiKeyForStorage : llmForm.api_key.trim(),
      });
      saveClientLlmSettings({
        version: 1,
        model: saved.model || llmForm.model.trim(),
        base_url: saved.base_url ?? llmForm.base_url.trim(),
        api_key: apiKeyForStorage,
        connection_verified: Boolean(saved.connection_test?.ok),
      });
      setLlmForm({
        model: saved.model || '',
        base_url: saved.base_url || '',
        api_key: '',
      });
      setLlmKeySet(Boolean(saved.api_key_set || saved.connection_test?.ok));
      setLlmMessage(saved.connection_test?.message || 'Language model settings saved.');
      onSaved?.(saved);
    } catch (err) {
      setLlmError(String(err.message || err));
    } finally {
      setLlmSaving(false);
    }
  }

  async function handleSaveResearch(e) {
    e.preventDefault();
    setResearchSaving(true);
    setResearchError('');
    setResearchMessage('');
    try {
      const saved = await saveResearchSettings({
        version: 1,
        deep_search_refs_per_paper: Number(researchRefsPerPaper),
        max_results_per_searcher: Number(searcherResultLimit),
        grader_mode: graderMode,
        strict_score_cutoff_pct: Number(strictScoreCutoffPct),
      });
      setResearchRefsPerPaper(Number(saved.deep_search_refs_per_paper) || 2);
      setSearcherResultLimit(Number(saved.max_results_per_searcher) || 10);
      setGraderMode(saved.grader_mode || 'balanced');
      setStrictScoreCutoffPct(Number(saved.strict_score_cutoff_pct) || 35);
      saveClientResearchSettings({
        version: 1,
        deep_search_refs_per_paper: Number(saved.deep_search_refs_per_paper) || 2,
        max_results_per_searcher: Number(saved.max_results_per_searcher) || 10,
        grader_mode: saved.grader_mode || 'balanced',
        strict_score_cutoff_pct: Number(saved.strict_score_cutoff_pct) || 35,
      });
      setResearchMessage('Research settings saved.');
      onSaved?.(saved);
    } catch (err) {
      setResearchError(String(err.message || err));
    } finally {
      setResearchSaving(false);
    }
  }

  if (!open) return null;

  return (
    <div className="drawer-overlay" onClick={onClose} role="presentation">
      <div className="drawer" onClick={(e) => e.stopPropagation()}>
        <h2>Settings</h2>

        <section className="settings-notify">
          <h3>Language model</h3>
          <p className="hint">
            {baseUrlLocked
              ? 'OpenAI model used by Conductor and research agents. Set the model name and your own API key.'
              : 'OpenAI-compatible chat API used by Conductor and research agents. Set the model name and either a base URL or API key (some setups use one, some both).'}
            {clientCredentialsOnly
              ? ' Saving runs a live connection test — that is what marks the model ready.'
              : ' Saving runs a live connection test before settings are applied.'}{' '}
            Credentials are remembered on this device only.
          </p>
          {llmLoading ? <p className="hint">Loading…</p> : null}
          {llmError ? <p className="error-inline">{llmError}</p> : null}
          {llmMessage ? <p className="hint">{llmMessage}</p> : null}
          {!llmLoading ? (
            <form onSubmit={handleSaveLlm}>
              <div className="mcp-field">
                <label htmlFor="llm-model">Model</label>
                <input
                  id="llm-model"
                  type="text"
                  value={llmForm.model}
                  onChange={(e) => setLlmForm((prev) => ({ ...prev, model: e.target.value }))}
                  placeholder="gpt-4o-mini"
                  autoComplete="off"
                  required
                />
              </div>
              {baseUrlLocked ? null : (
                <div className="mcp-field">
                  <label htmlFor="llm-base-url">Base URL</label>
                  <input
                    id="llm-base-url"
                    type="text"
                    list={clientCredentialsOnly ? 'llm-base-url-options' : undefined}
                    value={llmForm.base_url}
                    onChange={(e) => setLlmForm((prev) => ({ ...prev, base_url: e.target.value }))}
                    placeholder="https://api.openai.com/v1 (optional)"
                    autoComplete="off"
                  />
                  {clientCredentialsOnly ? (
                    <>
                      <datalist id="llm-base-url-options">
                        {baseUrlAllowlist.map((url) => (
                          <option key={url} value={url} />
                        ))}
                      </datalist>
                      <span className="hint">
                        This site accepts: {baseUrlAllowlist.join(', ')} — or leave it empty for
                        OpenAI.
                      </span>
                    </>
                  ) : null}
                </div>
              )}
              <div className="mcp-field">
                <label htmlFor="llm-api-key">API key</label>
                <input
                  id="llm-api-key"
                  type="password"
                  value={llmForm.api_key}
                  onChange={(e) => setLlmForm((prev) => ({ ...prev, api_key: e.target.value }))}
                  placeholder={
                    llmKeySet
                      ? '(unchanged — enter new value to replace)'
                      : baseUrlLocked
                        ? 'sk-…'
                        : 'sk-… — optional if base URL handles auth'
                  }
                  autoComplete="off"
                />
              </div>
              <button
                type="submit"
                className="secondary"
                disabled={llmSaving}
                style={{ marginTop: 12 }}
              >
                {llmSaving ? 'Testing connection…' : 'Save language model'}
              </button>
            </form>
          ) : null}
        </section>

        <section className="settings-notify">
          <h3>Literature search</h3>
          <p className="hint">
            Controls how Team 1 filters papers before scoring and which scored papers are offered at
            paper selection.
            {clientCredentialsOnly ? ' These preferences are stored on this device only.' : ''}
          </p>
          {researchLoading ? <p className="hint">Loading…</p> : null}
          {researchError ? <p className="error-inline">{researchError}</p> : null}
          {researchMessage ? <p className="hint">{researchMessage}</p> : null}
          {!researchLoading ? (
            <form onSubmit={handleSaveResearch}>
              <fieldset className="grader-mode-fieldset">
                <legend className="sr-only">Search mode</legend>
                {GRADER_MODE_OPTIONS.map((option) => {
                  const disabled = clientCredentialsOnly && option.id !== 'balanced';
                  return (
                    <label
                      key={option.id}
                      className={
                        'grader-mode-option' + (disabled ? ' grader-mode-option--disabled' : '')
                      }
                    >
                      <input
                        type="radio"
                        name="grader-mode"
                        value={option.id}
                        checked={graderMode === option.id}
                        onChange={() => {
                          if (disabled) return;
                          setGraderMode(option.id);
                        }}
                        disabled={disabled}
                      />
                      <span className="grader-mode-option-text">
                        <strong>{option.label}</strong>
                        {disabled ? (
                          <span className="mcp-unavailable-tag">Disabled for alpha</span>
                        ) : null}
                        <span className="hint">{option.description}</span>
                      </span>
                    </label>
                  );
                })}
              </fieldset>
              {graderMode === 'strict' ? (
                <div className="mcp-field" style={{ marginTop: 12 }}>
                  <label htmlFor="strict-score-cutoff">Minimum relevance score (%)</label>
                  <input
                    id="strict-score-cutoff"
                    type="number"
                    min={1}
                    max={100}
                    value={strictScoreCutoffPct}
                    onChange={(e) => setStrictScoreCutoffPct(Number(e.target.value))}
                    required
                  />
                  <p className="hint">
                    Papers scored below this percentage are omitted from the paper selection list.
                  </p>
                </div>
              ) : null}
              <div className="mcp-field" style={{ marginTop: 12 }}>
                <label htmlFor="searcher-result-limit">Searcher result limit</label>
                <input
                  id="searcher-result-limit"
                  type="number"
                  min={1}
                  max={100}
                  value={searcherResultLimit}
                  onChange={(e) => setSearcherResultLimit(Number(e.target.value))}
                  required
                />
                <p className="hint">
                  Maximum papers each Team 1 Searcher requests from the literature database per
                  search task. Higher values find more candidates but use more tokens and API quota.
                </p>
              </div>
              <div className="mcp-field" style={{ marginTop: 12 }}>
                <label htmlFor="deep-search-refs">Deep search references per accepted paper</label>
                <input
                  id="deep-search-refs"
                  type="number"
                  min={1}
                  max={20}
                  value={researchRefsPerPaper}
                  onChange={(e) => setResearchRefsPerPaper(Number(e.target.value))}
                  required
                />
                <p className="hint">
                  When deep search is enabled, maximum extra papers gathered per accepted paper from
                  its bibliography.
                </p>
              </div>
              <button
                type="submit"
                className="secondary"
                disabled={researchSaving}
                style={{ marginTop: 12 }}
              >
                {researchSaving ? 'Saving…' : 'Save literature search settings'}
              </button>
            </form>
          ) : null}
        </section>

        <section className="settings-notify">
          <h3>Desktop notifications</h3>
          <p className="hint">
            Get a Chrome / system alert when Maya pauses for your confirmation (search plan,
            relevance form, paper selection, or save to memory). Works best if you allow
            notifications when starting a run.
          </p>
          {notifyPermission === 'unsupported' ? (
            <p className="hint">This browser does not support notifications.</p>
          ) : (
            <div className="settings-notify-actions">
              <span className="hint">
                Status:{' '}
                <strong>
                  {!notifyPref
                    ? 'Disabled in Maya'
                    : notifyPermission === 'granted'
                      ? 'Allowed'
                      : notifyPermission === 'denied'
                        ? 'Blocked by browser'
                        : 'Not requested yet'}
                </strong>
              </span>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 8 }}>
                <button
                  type="button"
                  className="secondary"
                  onClick={handleEnableNotifications}
                  disabled={notifyPermission === 'granted' && notifyPref}
                >
                  Enable notifications
                </button>
                <button
                  type="button"
                  className="ghost"
                  onClick={handleDisableNotifications}
                  disabled={!notifyPref}
                >
                  Disable
                </button>
              </div>
              {notifyPermission === 'denied' && (
                <p className="hint" style={{ marginTop: 8 }}>
                  Unblock notifications for this site in Chrome → Site settings → Notifications.
                </p>
              )}
            </div>
          )}
        </section>

        <button type="button" className="secondary" onClick={onClose} style={{ marginTop: 16 }}>
          Close
        </button>
      </div>
    </div>
  );
}
