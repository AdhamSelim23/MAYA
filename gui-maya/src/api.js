/**
 * Conductor hub API (proxied to port 8002 in dev).
 */

import { clientCredentialsForRequest, paperSourceHeaders } from './utils/clientCredentials.js';

const API = '/api';

let activeOwnerToken = '';

export function setActiveOwnerToken(token) {
  activeOwnerToken = token ? String(token) : '';
}

export function getActiveOwnerToken() {
  return activeOwnerToken;
}

function ownerHeaders() {
  if (!activeOwnerToken) return {};
  return { 'X-Maya-Owner-Token': activeOwnerToken };
}

export class AuthRequiredError extends Error {
  constructor(message = 'Authentication required') {
    super(message);
    this.name = 'AuthRequiredError';
    this.status = 401;
  }
}

export class HttpError extends Error {
  constructor(message, status = 0) {
    super(message);
    this.name = 'HttpError';
    this.status = status;
  }
}

async function request(path, options = {}) {
  const { headers: optionHeaders, ...rest } = options;
  let response;
  try {
    response = await fetch(`${API}${path}`, {
      ...rest,
      credentials: 'same-origin',
      headers: {
        'Content-Type': 'application/json',
        ...ownerHeaders(),
        ...optionHeaders,
      },
    });
  } catch (err) {
    const network = new HttpError(err?.message || 'Failed to fetch', 0);
    network.cause = err;
    throw network;
  }
  const data = await response.json().catch(() => ({}));
  if (response.status === 401) {
    const message = data.detail || data.error || 'Authentication required';
    throw new AuthRequiredError(typeof message === 'string' ? message : JSON.stringify(message));
  }
  if (!response.ok) {
    const message = data.detail || data.error || response.statusText;
    throw new HttpError(
      typeof message === 'string' ? message : JSON.stringify(message),
      response.status
    );
  }
  return data;
}

export function getAuthStatus() {
  return request('/auth/status');
}

export function loginWithAccessCode(accessCode) {
  return request('/auth/login', {
    method: 'POST',
    body: JSON.stringify({ access_code: accessCode }),
  });
}

export function logoutSite() {
  return request('/auth/logout', { method: 'POST', body: '{}' });
}

export function startConductor(
  userPrompt,
  threadId = null,
  { deepSearch = false, clientCredentialsOnly = false } = {}
) {
  const body = { user_prompt: userPrompt, deep_search: Boolean(deepSearch) };
  if (threadId && threadId.trim()) {
    body.thread_id = threadId.trim();
  }
  if (clientCredentialsOnly) {
    const creds = clientCredentialsForRequest();
    if (creds.client_llm) body.client_llm = creds.client_llm;
    if (creds.client_mcp) body.client_mcp = creds.client_mcp;
    if (creds.client_research) body.client_research = creds.client_research;
  }
  return request('/conductor/start', {
    method: 'POST',
    body: JSON.stringify(body),
  });
}

export function resumeConductor(sessionId, payload, { clientCredentialsOnly = false } = {}) {
  const body = { ...payload };
  if (clientCredentialsOnly) {
    const creds = clientCredentialsForRequest();
    if (creds.client_llm) body.client_llm = creds.client_llm;
    if (creds.client_mcp) body.client_mcp = creds.client_mcp;
    if (creds.client_research) body.client_research = creds.client_research;
  }
  return request(`/conductor/${sessionId}/resume`, {
    method: 'POST',
    body: JSON.stringify(body),
  });
}

export function getStatus(sessionId) {
  return request(`/conductor/${sessionId}/status`);
}

export function getThreadMemoryStatus(threadId) {
  const id = (threadId || '').trim();
  if (!id) {
    return Promise.resolve({ thread_id: '', record_count: 0, used_before: false });
  }
  return request(`/conductor/memory/thread/${encodeURIComponent(id)}`);
}

/** Stop a run and delete its data from the server. Best effort: it expires anyway. */
export function cancelConductor(sessionId, ownerToken) {
  return request(`/conductor/${encodeURIComponent(sessionId)}/cancel`, {
    method: 'POST',
    body: '{}',
    headers: { 'X-Maya-Owner-Token': ownerToken },
  }).catch(() => null);
}

/**
 * Download a PDF through fetch rather than a plain link, so the owner token travels in
 * a header and never ends up in browser history or server logs.
 */
async function downloadPdf(path, fallbackName, extraHeaders = {}) {
  const response = await fetch(`${API}${path}`, {
    credentials: 'same-origin',
    headers: { ...ownerHeaders(), ...extraHeaders },
  });
  if (response.status === 401) {
    throw new AuthRequiredError('Authentication required');
  }
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    const message = data.detail || data.error || `Download failed (${response.status})`;
    throw new Error(typeof message === 'string' ? message : JSON.stringify(message));
  }
  const contentType = response.headers.get('content-type') || '';
  if (!contentType.includes('application/pdf')) {
    throw new Error('Server did not return a PDF file.');
  }
  const blob = await response.blob();
  const disposition = response.headers.get('content-disposition') || '';
  const match = /filename="?([^"]+)"?/i.exec(disposition);
  const objectUrl = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = objectUrl;
  anchor.download = match?.[1] || fallbackName;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  setTimeout(() => URL.revokeObjectURL(objectUrl), 10_000);
}

export function downloadPaperPdf(sessionId, candidateId, title = '') {
  return downloadPdf(
    `/conductor/${encodeURIComponent(sessionId)}/papers/${encodeURIComponent(candidateId)}/pdf`,
    `${(title || candidateId).replace(/[^\w.-]+/g, '_')}.pdf`,
    paperSourceHeaders()
  );
}

export function downloadRunReportPdf(sessionId) {
  return downloadPdf(
    `/conductor/${encodeURIComponent(sessionId)}/run-report.pdf`,
    'maya-run-report.pdf'
  );
}

export function downloadTokenUsagePdf(sessionId) {
  return downloadPdf(
    `/conductor/${encodeURIComponent(sessionId)}/token-usage.pdf`,
    'maya-token-usage.pdf'
  );
}

export function getReadiness() {
  return request('/conductor/readiness');
}

export function getLlmSettings() {
  return request('/conductor/llm-settings');
}

export function saveLlmSettings(payload, { skipConnectionTest = false } = {}) {
  const query = skipConnectionTest ? '?skip_connection_test=1' : '';
  return request(`/conductor/llm-settings${query}`, {
    method: 'PUT',
    body: JSON.stringify(payload),
  });
}

export function getResearchSettings() {
  return request('/conductor/research-settings');
}

export function saveResearchSettings(payload) {
  return request('/conductor/research-settings', {
    method: 'PUT',
    body: JSON.stringify(payload),
  });
}

export function getMcpProviders() {
  return request('/conductor/mcp-providers');
}

export function getMcpSettings() {
  return request('/conductor/mcp-settings');
}

export function saveMcpSettings(payload, { skipConnectionTest = false } = {}) {
  const query = skipConnectionTest ? '?skip_connection_test=1' : '';
  return request(`/conductor/mcp-settings${query}`, {
    method: 'PUT',
    body: JSON.stringify(payload),
  });
}

export async function uploadUserPaper(sessionId, { file, title = '', doi = '', url = '' }) {
  const form = new FormData();
  form.append('file', file);
  form.append('title', title);
  form.append('doi', doi);
  form.append('url', url);

  const response = await fetch(`${API}/conductor/${encodeURIComponent(sessionId)}/uploads`, {
    method: 'POST',
    credentials: 'same-origin',
    headers: { ...ownerHeaders() },
    body: form,
  });
  const data = await response.json().catch(() => ({}));
  if (response.status === 401) {
    throw new AuthRequiredError(
      typeof data.detail === 'string' ? data.detail : 'Authentication required'
    );
  }
  if (!response.ok) {
    const message = data.detail || data.error || response.statusText;
    throw new Error(typeof message === 'string' ? message : JSON.stringify(message));
  }
  return data;
}
