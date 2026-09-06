import ContentPanel from '../components/layout/ContentPanel.jsx';
import { ContinueFooter, HeaderBrand } from '../components/layout/SessionMeta.jsx';

export default function ConfirmFormPage({
  relevanceForm,
  weightSum,
  onUpdateCriterion,
  onAddCriterion,
  onRemoveCriterion,
  onUpdateFormula,
  busy,
  onSubmit,
  threadId,
  model,
  database,
}) {
  if (!relevanceForm) return null;

  return (
    <div className="maya-screen">
      <HeaderBrand />
      <form className="maya-page-layout" onSubmit={onSubmit}>
        <ContentPanel title="Confirm Relevance Form" badge="Research Team · Setup Phase">
          <p className="maya-hint">
            Define scoring criteria. Weights should add up to 1.0 (current sum:{' '}
            {weightSum.toFixed(2)}).
          </p>

          <div data-tutorial="g2-criteria">
            {(relevanceForm.criteria || []).map((c, i) => (
              <div key={c.id || i} className="maya-field-row">
                <div className="maya-field-group">
                  <label>Id</label>
                  <input
                    type="text"
                    value={c.id || ''}
                    onChange={(e) => onUpdateCriterion(i, 'id', e.target.value)}
                  />
                </div>
                <div className="maya-field-group">
                  <label>Name</label>
                  <input
                    type="text"
                    value={c.name || ''}
                    onChange={(e) => onUpdateCriterion(i, 'name', e.target.value)}
                  />
                </div>
                <div className="maya-field-group">
                  <label>Description</label>
                  <input
                    type="text"
                    value={c.description || ''}
                    onChange={(e) => onUpdateCriterion(i, 'description', e.target.value)}
                  />
                </div>
                <div className="maya-field-group">
                  <label>Scoring guide</label>
                  <input
                    type="text"
                    value={c.scoring_guide || ''}
                    onChange={(e) => onUpdateCriterion(i, 'scoring_guide', e.target.value)}
                  />
                </div>
                <div className="maya-field-group">
                  <label>Weight (0–1)</label>
                  <input
                    type="number"
                    min="0"
                    max="1"
                    step="0.05"
                    value={c.weight ?? 0}
                    onChange={(e) =>
                      onUpdateCriterion(i, 'weight', parseFloat(e.target.value) || 0)
                    }
                  />
                </div>
                <button
                  type="button"
                  className="maya-btn-secondary"
                  onClick={() => onRemoveCriterion(i)}
                >
                  Remove criterion
                </button>
              </div>
            ))}
            <button type="button" className="maya-btn-ghost" onClick={onAddCriterion}>
              + Add criterion
            </button>
          </div>

          <div className="maya-field-group" style={{ marginTop: 24 }}>
            <label>Total score formula</label>
            <input
              type="text"
              value={relevanceForm.total_score_formula || 'weighted_sum'}
              onChange={(e) => onUpdateFormula(e.target.value)}
            />
          </div>
        </ContentPanel>

        <ContinueFooter
          threadId={threadId}
          model={model}
          database={database}
          type="submit"
          disabled={busy}
          busyLabel="Running search…"
        />
      </form>
    </div>
  );
}
