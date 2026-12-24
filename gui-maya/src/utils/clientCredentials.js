/**
 * Per-browser settings storage for public deployments.
 *
 * API keys and all user settings stay in localStorage on the visitor's device.
 * They are never written to shared server disk. The server may receive them
 * ephemerally for a single run/request, then discard them.
 */

const LLM_KEY = 'maya-client-llm';
const MCP_KEY = 'maya-client-mcp';
const RESEARCH_KEY = 'maya-client-research';
/** Legacy cookie used before research settings moved to localStorage. */
const RESEARCH_COOKIE = 'maya_research_settings';

function readJson(key) {
  if (typeof window === 'undefined') return null;
  try {
    const raw = localStorage.getItem(key);
    if (!raw) return null;
    return JSON.parse(raw);
  } catch {
    return null;
  }
}

function writeJson(key, value) {
  if (typeof window === 'undefined') return;
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // Quota exceeded or private mode — ignore.
  }
}

export function loadClientLlmSettings() {
  const data = readJson(LLM_KEY);
  if (!data || typeof data !== 'object') return null;
  if (!String(data.model || '').trim()) return null;
  return {
    version: data.version || 1,
    model: String(data.model || '').trim(),
    base_url: String(data.base_url || '').trim(),
    api_key: String(data.api_key || '').trim(),
    connection_verified: Boolean(data.connection_verified),
  };
}

export function saveClientLlmSettings(payload) {
  if (!payload || !String(payload.model || '').trim()) return;
  writeJson(LLM_KEY, {
    version: payload.version || 1,
    model: String(payload.model || '').trim(),
    base_url: String(payload.base_url || '').trim(),
    api_key: String(payload.api_key || '').trim(),
    connection_verified: Boolean(payload.connection_verified),
  });
}

export function loadClientMcpSettings() {
  const data = readJson(MCP_KEY);
  if (!data || typeof data !== 'object') return null;
  if (!String(data.unpaywall_email || '').includes('@')) return null;
  if (!data.providers || typeof data.providers !== 'object') return null;
  return {
    version: data.version || 1,
    unpaywall_email: String(data.unpaywall_email || '').trim(),
    providers: data.providers,
  };
}

export function saveClientMcpSettings(payload) {
  if (!payload || !String(payload.unpaywall_email || '').includes('@')) return;
  if (!payload.providers || typeof payload.providers !== 'object') return;
  writeJson(MCP_KEY, {
    version: payload.version || 1,
    unpaywall_email: String(payload.unpaywall_email || '').trim(),
    providers: payload.providers,
  });
}

/** True when the user has stored a Semantic Scholar API key (for deep search on alpha). */
export function hasSemanticScholarApiKey(mcp = loadClientMcpSettings()) {
  const cfg = mcp?.providers?.semantic_scholar;
  if (!cfg || typeof cfg !== 'object') return false;
  return Boolean(String(cfg.api_key || '').trim() || cfg.api_key_set);
}

/**
 * Force OpenAlex to be the only enabled database in stored MCP settings.
 *
 * The alpha (client-credentials-only) build only supports OpenAlex, but a user
 * may have selected arXiv / Semantic Scholar before that restriction existed.
 * Normalizing here keeps the info panel and the run request consistent with the
 * UI, which disables the other providers. Returns true when a change was made.
 */
export function forceOpenAlexOnlyMcp() {
  const data = readJson(MCP_KEY);
  if (!data || typeof data !== 'object' || !data.providers) return false;
  const providers = data.providers;
  let changed = false;
  for (const [id, cfg] of Object.entries(providers)) {
    if (!cfg || typeof cfg !== 'object') continue;
    const shouldEnable = id === 'openalex';
    if (Boolean(cfg.enabled) !== shouldEnable) {
      providers[id] = { ...cfg, enabled: shouldEnable };
      changed = true;
    }
  }
  if (!providers.openalex) {
    providers.openalex = { enabled: true, api_url: 'https://api.openalex.org' };
    changed = true;
  }
  if (changed) writeJson(MCP_KEY, { ...data, providers });
  return changed;
}

/**
 * Drop a stored base URL that this public site does not accept.
 *
 * The API key goes with it: it was meant for that address, not for the default one.
 */
export function dropDisallowedBaseUrl(allowlist = []) {
  const stored = loadClientLlmSettings();
  if (!stored?.base_url || allowlist.some((url) => sameBaseUrl(url, stored.base_url))) {
    return false;
  }
  saveClientLlmSettings({ ...stored, base_url: '', api_key: '', connection_verified: false });
  return true;
}

export function sameBaseUrl(a, b) {
  const clean = (value) =>
    String(value || '')
      .trim()
      .replace(/\/+$/, '');
  return clean(a) === clean(b);
}

/** The stored key, but only for the base URL it was saved with. */
export function storedKeyForBaseUrl(baseUrl) {
  const stored = loadClientLlmSettings();
  return stored && sameBaseUrl(stored.base_url, baseUrl) ? stored.api_key : '';
}

/** Lets the server find a paper's PDF with the visitor's own accounts (public mode). */
export function paperSourceHeaders() {
  const mcp = loadClientMcpSettings();
  const headers = {};
  const key = String(mcp?.providers?.openalex?.api_key || '').trim();
  if (key) headers['X-Maya-OpenAlex-Key'] = key;
  if (mcp?.unpaywall_email) headers['X-Maya-Unpaywall-Email'] = mcp.unpaywall_email;
  // Header values must be printable ASCII, or fetch() throws.
  return Object.fromEntries(
    Object.entries(headers).filter(([, value]) => /^[\x20-\x7e]+$/.test(value))
  );
}

export function clearClientCredentials() {
  if (typeof window === 'undefined') return;
  localStorage.removeItem(LLM_KEY);
  localStorage.removeItem(MCP_KEY);
  clearClientResearchSettings();
}

function readResearchCookie() {
  if (typeof document === 'undefined') return null;
  const prefix = `${RESEARCH_COOKIE}=`;
  const parts = document.cookie.split(';').map((part) => part.trim());
  const entry = parts.find((part) => part.startsWith(prefix));
  if (!entry) return null;
  try {
    return JSON.parse(decodeURIComponent(entry.slice(prefix.length)));
  } catch {
    return null;
  }
}

function clearResearchCookie() {
  if (typeof document === 'undefined') return;
  document.cookie = `${RESEARCH_COOKIE}=;path=/;max-age=0;SameSite=Lax`;
}

function normalizeResearchPayload(data) {
  if (!data || typeof data !== 'object') return null;
  const graderMode = String(data.grader_mode || 'balanced')
    .trim()
    .toLowerCase();
  if (!['strict', 'balanced', 'open'].includes(graderMode)) return null;
  const refs = Number(data.deep_search_refs_per_paper);
  const limit = Number(data.max_results_per_searcher);
  const cutoff = Number(data.strict_score_cutoff_pct);
  if (!Number.isFinite(refs) || refs < 1) return null;
  if (!Number.isFinite(limit) || limit < 1) return null;
  if (!Number.isFinite(cutoff) || cutoff < 1) return null;
  return {
    version: data.version || 1,
    deep_search_refs_per_paper: refs,
    max_results_per_searcher: limit,
    grader_mode: graderMode,
    strict_score_cutoff_pct: cutoff,
  };
}

export function loadClientResearchSettings() {
  const fromStorage = normalizeResearchPayload(readJson(RESEARCH_KEY));
  if (fromStorage) return fromStorage;

  // One-time migration from the old cookie (cookies were sent to the server).
  const fromCookie = normalizeResearchPayload(readResearchCookie());
  if (fromCookie) {
    writeJson(RESEARCH_KEY, fromCookie);
    clearResearchCookie();
    return fromCookie;
  }
  return null;
}

export function saveClientResearchSettings(payload) {
  const normalized = normalizeResearchPayload(payload);
  if (!normalized) return;
  writeJson(RESEARCH_KEY, normalized);
  clearResearchCookie();
}

export function clearClientResearchSettings() {
  if (typeof window !== 'undefined') {
    localStorage.removeItem(RESEARCH_KEY);
  }
  clearResearchCookie();
}

export function clientCredentialsReady() {
  const llm = loadClientLlmSettings();
  const mcp = loadClientMcpSettings();
  const model = String(llm?.model || '').trim();
  const baseUrl = String(llm?.base_url || '').trim();
  const apiKey = String(llm?.api_key || '').trim();
  const connectionVerified = Boolean(llm?.connection_verified);
  const modelReady =
    Boolean(model) && (connectionVerified || apiKey.length > 0 || baseUrl.length > 0);
  const databaseReady = String(mcp?.unpaywall_email || '').includes('@');
  return {
    ready: modelReady && databaseReady,
    modelReady,
    databaseReady,
    llm,
    mcp,
  };
}

export function clientCredentialsForRequest() {
  return {
    client_llm: loadClientLlmSettings(),
    client_mcp: loadClientMcpSettings(),
    client_research: loadClientResearchSettings(),
  };
}
