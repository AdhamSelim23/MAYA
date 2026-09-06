/**
 * Conductor hub API (proxied to port 8002 in dev).
 */

import { clientCredentialsForRequest } from "./utils/clientCredentials.js";

const API = "/api";

async function request(path, options = {}) {
  const response = await fetch(`${API}${path}`, {
    headers: { "Content-Type": "application/json", ...options.headers },
    ...options,
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const message = data.detail || data.error || response.statusText;
    throw new Error(typeof message === "string" ? message : JSON.stringify(message));
  }
  return data;
}

export function startConductor(
  userPrompt,
  threadId = null,
  { deepSearch = false, clientCredentialsOnly = false } = {},
) {
  const body = { user_prompt: userPrompt, deep_search: Boolean(deepSearch) };
  if (threadId && threadId.trim()) {
    body.thread_id = threadId.trim();
  }
  if (clientCredentialsOnly) {
    const creds = clientCredentialsForRequest();
    if (creds.client_llm) body.client_llm = creds.client_llm;
    if (creds.client_mcp) body.client_mcp = creds.client_mcp;
  }
  return request("/conductor/start", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function resumeConductor(
  sessionId,
  payload,
  { clientCredentialsOnly = false } = {},
) {
  const body = { ...payload };
  if (clientCredentialsOnly) {
    const creds = clientCredentialsForRequest();
    if (creds.client_llm) body.client_llm = creds.client_llm;
    if (creds.client_mcp) body.client_mcp = creds.client_mcp;
  }
  return request(`/conductor/${sessionId}/resume`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function getStatus(sessionId) {
  return request(`/conductor/${sessionId}/status`);
}

export function getThreadMemoryStatus(threadId) {
  const id = (threadId || "").trim();
  if (!id) {
    return Promise.resolve({ thread_id: "", record_count: 0, used_before: false });
  }
  return request(`/conductor/memory/thread/${encodeURIComponent(id)}`);
}

export function paperPdfUrl(sessionId, candidateId) {
  return `${API}/conductor/${encodeURIComponent(sessionId)}/papers/${encodeURIComponent(candidateId)}/pdf`;
}

export async function downloadPaperPdf(sessionId, candidateId, title = "") {
  const url = paperPdfUrl(sessionId, candidateId);
  const response = await fetch(url);
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    const message = data.detail || data.error || `Download failed (${response.status})`;
    throw new Error(typeof message === "string" ? message : JSON.stringify(message));
  }
  const contentType = response.headers.get("content-type") || "";
  if (!contentType.includes("application/pdf")) {
    throw new Error("Server did not return a PDF file.");
  }
  const blob = await response.blob();
  const disposition = response.headers.get("content-disposition") || "";
  let filename = `${(title || candidateId).replace(/[^\w.-]+/g, "_")}.pdf`;
  const match = /filename="?([^"]+)"?/i.exec(disposition);
  if (match?.[1]) {
    filename = match[1];
  }
  const objectUrl = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = objectUrl;
  anchor.download = filename;
  anchor.click();
  URL.revokeObjectURL(objectUrl);
}

export function runReportPdfUrl(sessionId) {
  return `${API}/conductor/${encodeURIComponent(sessionId)}/run-report.pdf`;
}

export function tokenUsagePdfUrl(sessionId) {
  return `${API}/conductor/${encodeURIComponent(sessionId)}/token-usage.pdf`;
}

export function getReadiness() {
  return request("/conductor/readiness");
}

export function getLlmSettings() {
  return request("/conductor/llm-settings");
}

export function saveLlmSettings(payload, { skipConnectionTest = false } = {}) {
  const query = skipConnectionTest ? "?skip_connection_test=1" : "";
  return request(`/conductor/llm-settings${query}`, {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

export function getResearchSettings() {
  return request("/conductor/research-settings");
}

export function saveResearchSettings(payload) {
  return request("/conductor/research-settings", {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

export function getMcpProviders() {
  return request("/conductor/mcp-providers");
}

export function getMcpSettings() {
  return request("/conductor/mcp-settings");
}

export function saveMcpSettings(payload, { skipConnectionTest = false } = {}) {
  const query = skipConnectionTest ? "?skip_connection_test=1" : "";
  return request(`/conductor/mcp-settings${query}`, {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

export async function uploadUserPaper(sessionId, { file, title = "", doi = "", url = "" }) {
  const form = new FormData();
  form.append("file", file);
  form.append("title", title);
  form.append("doi", doi);
  form.append("url", url);

  const response = await fetch(`${API}/conductor/${encodeURIComponent(sessionId)}/uploads`, {
    method: "POST",
    body: form,
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const message = data.detail || data.error || response.statusText;
    throw new Error(typeof message === "string" ? message : JSON.stringify(message));
  }
  return data;
}
