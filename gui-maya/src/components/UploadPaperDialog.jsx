import { useEffect, useId, useRef, useState } from 'react';

export default function UploadPaperDialog({ open, busy, onClose, onUpload }) {
  const titleId = useId();
  const [title, setTitle] = useState('');
  const [doi, setDoi] = useState('');
  const [url, setUrl] = useState('');
  const [file, setFile] = useState(null);
  const [localError, setLocalError] = useState('');
  const fileRef = useRef(null);

  useEffect(() => {
    if (!open) return;
    setTitle('');
    setDoi('');
    setUrl('');
    setFile(null);
    setLocalError('');
    if (fileRef.current) fileRef.current.value = '';
  }, [open]);

  if (!open) return null;

  function handleSubmit(e) {
    e.preventDefault();
    setLocalError('');
    if (!file) {
      setLocalError('Choose a PDF file.');
      return;
    }
    if (!file.name.toLowerCase().endsWith('.pdf')) {
      setLocalError('Only PDF files are supported.');
      return;
    }
    onUpload({
      file,
      title: title.trim(),
      doi: doi.trim(),
      url: url.trim(),
    });
  }

  return (
    <div className="maya-dialog-overlay" role="presentation" onClick={onClose}>
      <div
        className="maya-dialog maya-upload-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        onClick={(e) => e.stopPropagation()}
      >
        <h2 id={titleId}>Add your own paper (PDF)</h2>
        <p className="maya-hint">
          Optional metadata helps links and citations. The PDF will be analyzed with your selected
          papers.
        </p>
        <form onSubmit={handleSubmit}>
          <div className="mcp-field">
            <label htmlFor="upload-pdf-file">PDF file</label>
            <input
              ref={fileRef}
              id="upload-pdf-file"
              type="file"
              accept="application/pdf,.pdf"
              onChange={(e) => setFile(e.target.files?.[0] || null)}
              required
            />
          </div>
          <div className="mcp-field">
            <label htmlFor="upload-pdf-title">Title (optional)</label>
            <input
              id="upload-pdf-title"
              type="text"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Paper title"
            />
          </div>
          <div className="mcp-field">
            <label htmlFor="upload-pdf-doi">DOI (optional)</label>
            <input
              id="upload-pdf-doi"
              type="text"
              value={doi}
              onChange={(e) => setDoi(e.target.value)}
              placeholder="10.1234/example"
            />
          </div>
          <div className="mcp-field">
            <label htmlFor="upload-pdf-url">Paper link (optional)</label>
            <input
              id="upload-pdf-url"
              type="url"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              placeholder="https://…"
            />
          </div>
          {localError ? <p className="error-inline">{localError}</p> : null}
          <div className="maya-dialog-actions">
            <button type="button" className="maya-btn-ghost" onClick={onClose} disabled={busy}>
              Cancel
            </button>
            <button type="submit" className="maya-btn-secondary" disabled={busy}>
              {busy ? 'Uploading…' : 'Add paper'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
