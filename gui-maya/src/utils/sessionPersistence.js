const STORAGE_KEY = 'maya-active-session';

export function loadPersistedSession() {
  if (typeof window === 'undefined') return null;
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return null;
    const data = JSON.parse(raw);
    if (!data?.sessionId) return null;
    return data;
  } catch {
    return null;
  }
}

export function persistSession({ sessionId, userPrompt = '', threadId = '', ownerToken = '' }) {
  if (typeof window === 'undefined' || !sessionId) return;
  localStorage.setItem(
    STORAGE_KEY,
    JSON.stringify({
      sessionId,
      userPrompt,
      threadId,
      ownerToken: ownerToken || '',
    })
  );
}

export function clearPersistedSession() {
  if (typeof window === 'undefined') return;
  localStorage.removeItem(STORAGE_KEY);
}
