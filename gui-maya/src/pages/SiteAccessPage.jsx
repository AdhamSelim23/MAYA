import { useState } from 'react';
import { loginWithAccessCode } from '../api.js';

export default function SiteAccessPage({ onAuthenticated }) {
  const [accessCode, setAccessCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function handleSubmit(event) {
    event.preventDefault();
    if (!accessCode.trim() || busy) return;
    setBusy(true);
    setError('');
    try {
      await loginWithAccessCode(accessCode.trim());
      onAuthenticated?.();
    } catch (err) {
      setError(err.message || 'Invalid access code');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="maya-site-gate">
      <div className="maya-site-gate-card">
        <h1 className="maya-site-gate-title">MAYA access</h1>
        <p className="maya-site-gate-copy">
          This public Alpha (0.3.2) requires a shared access code before research runs can use the
          API. You will still enter your own LLM key in Settings — token costs are yours.
        </p>
        <form className="maya-site-gate-form" onSubmit={handleSubmit}>
          <label className="maya-site-gate-label" htmlFor="maya-site-access-code">
            Access code
          </label>
          <input
            id="maya-site-access-code"
            className="maya-site-gate-input"
            type="password"
            autoComplete="current-password"
            value={accessCode}
            onChange={(e) => setAccessCode(e.target.value)}
            disabled={busy}
            placeholder="Enter access code"
          />
          {error ? <p className="maya-site-gate-error">{error}</p> : null}
          <button
            type="submit"
            className="maya-site-gate-submit"
            disabled={busy || !accessCode.trim()}
          >
            {busy ? 'Checking…' : 'Continue'}
          </button>
        </form>
      </div>
    </div>
  );
}
