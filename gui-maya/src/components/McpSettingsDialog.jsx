import { useEffect, useState } from 'react';
import { getMcpProviders, getMcpSettings, saveMcpSettings } from '../api.js';
import { loadClientMcpSettings, saveClientMcpSettings } from '../utils/clientCredentials.js';

function emptyProviderForm(spec, activeId) {
  const cfg = { enabled: spec.id === activeId };
  for (const field of spec.fields || []) {
    cfg[field.key] = field.default ?? '';
  }
  return cfg;
}

function mergeSettingsWithSchema(providersSchema, settingsPayload) {
  const saved = settingsPayload?.providers || {};
  const activeId =
    settingsPayload?.active_source || settingsPayload?.enabled_sources?.[0] || 'openalex';
  const out = {};
  for (const spec of providersSchema) {
    const base = emptyProviderForm(spec, activeId);
    const row = saved[spec.id] || {};
    out[spec.id] = {
      ...base,
      ...row,
      enabled: spec.id === activeId,
    };
    for (const field of spec.fields || []) {
      if (field.secret && row[`${field.key}_set`] && !row[field.key]) {
        out[spec.id][`${field.key}_set`] = true;
      }
    }
  }
  return out;
}

function activeSourceFromForm(form, providersSchema) {
  for (const spec of providersSchema) {
    if (form[spec.id]?.enabled) return spec.id;
  }
  return 'openalex';
}

function mergeMcpPayloadForStorage(payload) {
  const previous = loadClientMcpSettings();
  if (!previous?.providers) {
    return payload;
  }
  const providers = { ...payload.providers };
  for (const [providerId, cfg] of Object.entries(providers)) {
    if (!cfg || typeof cfg !== 'object') continue;
    const prev = previous.providers[providerId];
    if (!prev || typeof prev !== 'object') continue;
    const merged = { ...cfg };
    // A saved API key only belongs to the address it was entered for.
    if (cfg.api_url && prev.api_url && cfg.api_url !== prev.api_url) continue;
    for (const [key, value] of Object.entries(cfg)) {
      if (key.endsWith('_set')) continue;
      // Never carry over the active-provider flag (or any boolean): doing so
      // re-enables the previously selected database and reverts the switch.
      if (key === 'enabled' || typeof value === 'boolean') continue;
      if (!String(value || '').trim() && String(prev[key] || '').trim()) {
        merged[key] = prev[key];
      }
    }
    providers[providerId] = merged;
  }
  return { ...payload, providers };
}

export default function McpSettingsDialog({
  open,
  onClose,
  onSaved,
  clientCredentialsOnly = false,
}) {
  const [providersSchema, setProvidersSchema] = useState([]);
  const [unpaywallEmail, setUnpaywallEmail] = useState('');
  const [form, setForm] = useState({});
  const [activeSource, setActiveSource] = useState('openalex');
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    setLoading(true);
    setError('');
    setMessage('');
    Promise.all([
      getMcpProviders(),
      clientCredentialsOnly ? Promise.resolve(null) : getMcpSettings(),
    ])
      .then(([schemaRes, settingsRes]) => {
        if (cancelled) return;
        const schema = schemaRes.providers || [];
        setProvidersSchema(schema);
        const stored = loadClientMcpSettings();
        // During the alpha (client-credentials-only) build, only OpenAlex is
        // available, so force it active even if a prior selection persisted.
        const effectiveSettings = clientCredentialsOnly
          ? {
              version: stored?.version || 1,
              unpaywall_email: stored?.unpaywall_email || '',
              providers: stored?.providers || {},
              active_source: 'openalex',
              enabled_sources: [],
            }
          : settingsRes;
        setUnpaywallEmail(effectiveSettings?.unpaywall_email || '');
        const merged = mergeSettingsWithSchema(schema, effectiveSettings);
        setForm(merged);
        setActiveSource(
          effectiveSettings?.active_source ||
            effectiveSettings?.enabled_sources?.[0] ||
            activeSourceFromForm(merged, schema)
        );
      })
      .catch((err) => {
        if (!cancelled) setError(String(err.message || err));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open, clientCredentialsOnly]);

  function selectActiveProvider(providerId) {
    if (clientCredentialsOnly && providerId !== 'openalex') return;
    setActiveSource(providerId);
    setForm((prev) => {
      const next = { ...prev };
      for (const spec of providersSchema) {
        next[spec.id] = {
          ...(next[spec.id] || {}),
          enabled: spec.id === providerId,
        };
      }
      return next;
    });
  }

  function updateField(providerId, key, value) {
    setForm((prev) => ({
      ...prev,
      [providerId]: { ...(prev[providerId] || {}), [key]: value },
    }));
  }

  async function handleSave(e) {
    e.preventDefault();
    setSaving(true);
    setError('');
    setMessage('');
    try {
      let providers = form;
      if (clientCredentialsOnly) {
        // Alpha: literature search stays on OpenAlex; S2 key is stored for deep search only.
        providers = { ...form };
        for (const spec of providersSchema) {
          providers[spec.id] = {
            ...(providers[spec.id] || {}),
            enabled: spec.id === 'openalex',
          };
        }
      }
      const payload = {
        version: 1,
        unpaywall_email: unpaywallEmail.trim(),
        providers,
      };
      const saved = await saveMcpSettings(payload);
      saveClientMcpSettings(mergeMcpPayloadForStorage(payload));
      setActiveSource(saved.active_source || saved.enabled_sources?.[0] || 'openalex');
      setUnpaywallEmail(saved.unpaywall_email || unpaywallEmail.trim());
      setForm(mergeSettingsWithSchema(providersSchema, saved));
      setMessage(
        saved.connection_test?.message || 'MCP settings saved. New searches use this database.'
      );
      onSaved?.(saved);
    } catch (err) {
      setError(String(err.message || err));
    } finally {
      setSaving(false);
    }
  }

  if (!open) return null;

  const activeLabel =
    providersSchema.find((spec) => spec.id === activeSource)?.label || activeSource;

  return (
    <div className="drawer-overlay" onClick={onClose} role="presentation">
      <div className="drawer mcp-settings-drawer" onClick={(e) => e.stopPropagation()}>
        <h2>MCP databases</h2>
        <p className="hint">
          {clientCredentialsOnly
            ? 'Literature search uses OpenAlex during the alpha. Add your Unpaywall email below. To use deep search, add a Semantic Scholar API key (stored on this device only).'
            : 'Select one literature database for Searchers. Add your own Unpaywall email and optional database API keys. Saving runs a live connection test and remembers credentials on this device only.'}
        </p>

        {loading ? <p className="hint">Loading…</p> : null}
        {error ? <p className="error-inline">{error}</p> : null}
        {message ? <p className="hint">{message}</p> : null}

        {!loading && providersSchema.length > 0 ? (
          <form onSubmit={handleSave}>
            <div className="mcp-field" style={{ marginBottom: 16 }}>
              <label htmlFor="mcp-unpaywall-email">Your Unpaywall email</label>
              <input
                id="mcp-unpaywall-email"
                type="email"
                value={unpaywallEmail}
                onChange={(e) => setUnpaywallEmail(e.target.value)}
                placeholder="you@university.edu"
                autoComplete="email"
                required
              />
              <span className="hint">
                Required by Unpaywall for full-text PDF access. Use your own email address.
              </span>
            </div>
            {providersSchema.map((spec) => {
              const cfg = form[spec.id] || {};
              const isActive = Boolean(cfg.enabled);
              const deepSearchOnly = clientCredentialsOnly && spec.id === 'semantic_scholar';
              const unavailable =
                clientCredentialsOnly && spec.id !== 'openalex' && !deepSearchOnly;
              return (
                <section
                  key={spec.id}
                  className={
                    'mcp-provider-card' +
                    (unavailable ? ' mcp-provider-card--unavailable' : '') +
                    (deepSearchOnly ? ' mcp-provider-card--deep-search' : '')
                  }
                >
                  <label className="mcp-provider-toggle">
                    <input
                      type="radio"
                      name="active_mcp_provider"
                      checked={isActive}
                      onChange={() => selectActiveProvider(spec.id)}
                      disabled={unavailable || deepSearchOnly}
                    />
                    <strong>{spec.label}</strong>
                    {spec.recommended ? (
                      <span className="mcp-recommended-tag">Recommended</span>
                    ) : null}
                    {unavailable ? (
                      <span className="mcp-unavailable-tag">Unavailable during alpha</span>
                    ) : null}
                    {deepSearchOnly ? (
                      <span className="mcp-deep-search-tag">For deep search</span>
                    ) : null}
                  </label>
                  <p className="hint">{spec.description}</p>

                  {unavailable ? (
                    <p className="hint mcp-unavailable-note">
                      Not available during the alpha. Only OpenAlex can be used right now.
                    </p>
                  ) : deepSearchOnly ? (
                    <>
                      <p className="hint mcp-deep-search-note">
                        Deep search follows references via Semantic Scholar. Literature search still
                        uses OpenAlex — add your API key here, then enable deep search on the home
                        screen.
                      </p>
                      {(spec.fields || [])
                        .filter((field) => field.secret)
                        .map((field) => (
                          <div key={field.key} className="mcp-field">
                            <label htmlFor={`${spec.id}-${field.key}`}>{field.label}</label>
                            <input
                              id={`${spec.id}-${field.key}`}
                              type="password"
                              value={cfg[field.key] ?? ''}
                              placeholder={
                                cfg[`${field.key}_set`]
                                  ? '(unchanged — enter new value to replace)'
                                  : field.placeholder || ''
                              }
                              onChange={(e) => updateField(spec.id, field.key, e.target.value)}
                              autoComplete="off"
                            />
                            {field.help_text ? (
                              <span className="hint">{field.help_text}</span>
                            ) : null}
                          </div>
                        ))}
                    </>
                  ) : (
                    (spec.fields || []).map((field) => (
                      <div key={field.key} className="mcp-field">
                        <label htmlFor={`${spec.id}-${field.key}`}>{field.label}</label>
                        <input
                          id={`${spec.id}-${field.key}`}
                          type={field.field_type === 'password' ? 'password' : 'text'}
                          value={cfg[field.key] ?? ''}
                          placeholder={
                            field.secret && cfg[`${field.key}_set`]
                              ? '(unchanged — enter new value to replace)'
                              : field.placeholder || ''
                          }
                          onChange={(e) => updateField(spec.id, field.key, e.target.value)}
                          disabled={!isActive}
                          autoComplete="off"
                        />
                        {field.help_text ? <span className="hint">{field.help_text}</span> : null}
                      </div>
                    ))
                  )}
                </section>
              );
            })}

            <p className="hint">
              Active database: <strong>{activeLabel}</strong>
            </p>

            <div style={{ display: 'flex', gap: 8, marginTop: 16 }}>
              <button type="submit" className="secondary" disabled={saving}>
                {saving ? 'Testing connection…' : 'Save MCP settings'}
              </button>
              <button type="button" className="ghost" onClick={onClose}>
                Close
              </button>
            </div>
          </form>
        ) : null}
      </div>
    </div>
  );
}
