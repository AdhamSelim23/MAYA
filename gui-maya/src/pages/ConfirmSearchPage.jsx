import ContentPanel from '../components/layout/ContentPanel.jsx';
import { ContinueFooter, HeaderBrand } from '../components/layout/SessionMeta.jsx';

export default function ConfirmSearchPage({
  variants,
  selectedIds,
  onToggleVariant,
  onAddVariant,
  onUpdateVariant,
  onRemoveVariant,
  canSubmit,
  tags,
  onUpdateTag,
  onAddTag,
  onRemoveTag,
  extractionScheme,
  onUpdateField,
  onAddField,
  onRemoveField,
  busy,
  onSubmit,
  threadId,
  model,
  database,
}) {
  return (
    <div className="maya-screen">
      <HeaderBrand />
      <form className="maya-page-layout" onSubmit={onSubmit}>
        <ContentPanel title="Confirm Search Plan" badge="Research Team · Setup Phase">
          <section data-tutorial="g1-variants">
            <h2 style={{ marginTop: 0, fontSize: '1.1rem' }}>Interpretations</h2>
            <p className="maya-hint">
              Choose how MAYA should interpret your research question, or add your own.
            </p>
            {variants.map((v, i) =>
              v.user_added ? (
                <div key={v.id} className="maya-variant-item maya-variant-item--custom">
                  <input
                    type="checkbox"
                    checked={selectedIds.includes(v.id)}
                    onChange={() => onToggleVariant(v.id)}
                    aria-label={`Include ${v.label || 'custom interpretation'}`}
                  />
                  <div className="maya-variant-custom-fields">
                    <div className="maya-field-group">
                      <label>Label</label>
                      <input
                        type="text"
                        value={v.label || ''}
                        onChange={(e) => onUpdateVariant(i, 'label', e.target.value)}
                        placeholder="Short name for this angle"
                      />
                    </div>
                    <div className="maya-field-group">
                      <label>Interpretation</label>
                      <textarea
                        rows={3}
                        value={v.interpretation_text || ''}
                        onChange={(e) => onUpdateVariant(i, 'interpretation_text', e.target.value)}
                        placeholder="Describe how MAYA should read your question for this search angle"
                      />
                    </div>
                    <button
                      type="button"
                      className="maya-btn-secondary"
                      onClick={() => onRemoveVariant(v.id)}
                    >
                      Remove interpretation
                    </button>
                  </div>
                </div>
              ) : (
                <label key={v.id} className="maya-variant-item">
                  <input
                    type="checkbox"
                    checked={selectedIds.includes(v.id)}
                    onChange={() => onToggleVariant(v.id)}
                  />
                  <div>
                    <strong>{v.label}</strong>
                    <p className="maya-hint" style={{ margin: '4px 0 0' }}>
                      {v.interpretation_text}
                    </p>
                  </div>
                </label>
              )
            )}
            <button type="button" className="maya-btn-ghost" onClick={onAddVariant}>
              + Add interpretation
            </button>
          </section>

          <section style={{ marginTop: 28 }}>
            <h2 style={{ fontSize: '1.1rem' }}>Search tags</h2>
            {tags.map((t, i) => (
              <div
                key={t.id || i}
                className="maya-field-row"
                {...(i === 0 ? { 'data-tutorial': 'g1-tags' } : {})}
              >
                <div className="maya-field-group">
                  <label>Id</label>
                  <input
                    type="text"
                    value={t.id || ''}
                    onChange={(e) => onUpdateTag(i, 'id', e.target.value)}
                  />
                </div>
                <div className="maya-field-group">
                  <label>Label</label>
                  <input
                    type="text"
                    value={t.label || ''}
                    onChange={(e) => onUpdateTag(i, 'label', e.target.value)}
                  />
                </div>
                <div className="maya-field-group">
                  <label>Description</label>
                  <input
                    type="text"
                    value={t.description || ''}
                    onChange={(e) => onUpdateTag(i, 'description', e.target.value)}
                  />
                </div>
                <div className="maya-field-group" style={{ gridColumn: '1 / -1' }}>
                  <label>Search terms (comma-separated)</label>
                  <input
                    type="text"
                    value={(t.search_terms || []).join(', ')}
                    onChange={(e) =>
                      onUpdateTag(
                        i,
                        'search_terms',
                        e.target.value
                          .split(',')
                          .map((s) => s.trim())
                          .filter(Boolean)
                      )
                    }
                  />
                </div>
                <button type="button" className="maya-btn-secondary" onClick={() => onRemoveTag(i)}>
                  Remove tag
                </button>
              </div>
            ))}
            <button type="button" className="maya-btn-ghost" onClick={onAddTag}>
              + Add tag
            </button>
          </section>

          <section style={{ marginTop: 28 }}>
            <h2 style={{ fontSize: '1.1rem' }}>Extraction fields</h2>
            {(extractionScheme.fields || []).map((f, i) => (
              <div key={i} className="maya-field-row">
                <div className="maya-field-group">
                  <label>Key</label>
                  <input
                    type="text"
                    value={f.key || ''}
                    onChange={(e) => onUpdateField(i, 'key', e.target.value)}
                  />
                </div>
                <div className="maya-field-group">
                  <label>Label</label>
                  <input
                    type="text"
                    value={f.label || ''}
                    onChange={(e) => onUpdateField(i, 'label', e.target.value)}
                  />
                </div>
                <div className="maya-field-group">
                  <label>Type</label>
                  <select
                    value={f.type || 'string'}
                    onChange={(e) => onUpdateField(i, 'type', e.target.value)}
                  >
                    <option value="string">string</option>
                    <option value="number">number</option>
                    <option value="boolean">boolean</option>
                    <option value="enum">enum</option>
                  </select>
                </div>
                <label style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <input
                    type="checkbox"
                    checked={!!f.required}
                    onChange={(e) => onUpdateField(i, 'required', e.target.checked)}
                  />
                  Required
                </label>
                {f.type === 'enum' && (
                  <div className="maya-field-group" style={{ gridColumn: '1 / -1' }}>
                    <label>Enum values (comma-separated)</label>
                    <input
                      type="text"
                      value={(f.enum_values || []).join(', ')}
                      onChange={(e) =>
                        onUpdateField(
                          i,
                          'enum_values',
                          e.target.value
                            .split(',')
                            .map((s) => s.trim())
                            .filter(Boolean)
                        )
                      }
                    />
                  </div>
                )}
                <button
                  type="button"
                  className="maya-btn-secondary"
                  onClick={() => onRemoveField(i)}
                >
                  Remove field
                </button>
              </div>
            ))}
            <button type="button" className="maya-btn-ghost" onClick={onAddField}>
              + Add field
            </button>
          </section>
        </ContentPanel>

        <ContinueFooter
          threadId={threadId}
          model={model}
          database={database}
          type="submit"
          disabled={busy || !canSubmit}
          busyLabel="Saving…"
        />
      </form>
    </div>
  );
}
