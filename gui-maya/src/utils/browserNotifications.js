/**
 * Desktop notifications when Maya pauses for a gate (G1, G2, G3, memory confirm).
 * Uses the Web Notifications API (Chrome taskbar / system tray).
 */

import { GATE_TITLES } from '../constants.js';

function describeStep(response) {
  const step = response?.step;
  if (step === 'g1') return 'Review and confirm your search plan.';
  if (step === 'g2') return 'Adjust the relevance scoring form.';
  if (step === 'g3') return 'Select papers for full-text analysis.';
  if (step === 'g_confirm') return 'Confirm saving this run to memory.';
  return 'Maya is waiting for your input.';
}

const GATE_STEPS = new Set(['g1', 'g2', 'g3', 'g_confirm']);

const PREF_KEY = 'maya_notify_pref';

let lastNotifiedKey = null;

export function notificationsPrefEnabled() {
  try {
    return localStorage.getItem(PREF_KEY) !== 'false';
  } catch {
    return true;
  }
}

export function setNotificationsPref(enabled) {
  try {
    localStorage.setItem(PREF_KEY, enabled ? 'true' : 'false');
  } catch {
    /* ignore */
  }
}

export function notificationSupport() {
  if (typeof window === 'undefined' || !('Notification' in window)) {
    return 'unsupported';
  }
  return Notification.permission;
}

/** Ask once (e.g. when starting a run). Returns permission string. */
export async function ensureNotificationPermission() {
  if (!notificationsPrefEnabled()) {
    return 'denied';
  }
  const support = notificationSupport();
  if (support === 'unsupported') return 'unsupported';
  if (support === 'granted') return 'granted';
  if (support === 'denied') return 'denied';
  return Notification.requestPermission();
}

export function resetGateNotificationDedup() {
  lastNotifiedKey = null;
}

/**
 * Show a system notification if the run is waiting on a gate.
 * Dedupes by session + step so polling does not spam.
 */
export function notifyIfGateWaiting(response) {
  if (!response || !notificationsPrefEnabled()) return;

  const step = response.step;
  if (!GATE_STEPS.has(step)) return;

  if (notificationSupport() !== 'granted') return;

  const sessionId = response.session_id || response.thread_id || 'session';
  const key = `${sessionId}:${step}`;
  if (lastNotifiedKey === key) return;
  lastNotifiedKey = key;

  const title = GATE_TITLES[step] || 'Maya needs your input';
  const detail = describeStep(response);
  const prompt = (response.user_prompt || '').trim();
  const body = prompt
    ? `${detail}\n\n${prompt.length > 120 ? `${prompt.slice(0, 117)}…` : prompt}`
    : detail;

  try {
    const notification = new Notification(title, {
      body,
      tag: key,
      requireInteraction: true,
    });
    notification.onclick = () => {
      window.focus();
      notification.close();
    };
  } catch {
    /* quota or policy — ignore */
  }
}
