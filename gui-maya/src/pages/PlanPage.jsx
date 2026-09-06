import { PLAN_STEP_LABELS } from '../constants.js';
import { HeaderBrand, ContinueFooter } from '../components/layout/SessionMeta.jsx';

export default function PlanPage({ macroPlan, threadId, model, database, busy }) {
  const steps = macroPlan?.steps || [];

  return (
    <div className="maya-screen">
      <HeaderBrand />
      <div className="maya-page-layout">
        <div className="maya-panel">
          <header className="maya-panel-header">
            <h1>Macro Plan</h1>
          </header>
          <div className="maya-plan-columns">
            {steps.length === 0 ? (
              <div className="maya-running-msg" style={{ gridColumn: '1 / -1' }}>
                <div className="maya-spinner" />
                <strong>Building your research plan…</strong>
                <p className="maya-hint">This usually takes a few seconds.</p>
              </div>
            ) : (
              steps.map((step) => (
                <div key={step.step_id} className="maya-plan-column">
                  <h3>
                    <span className={`maya-plan-dot ${step.status || 'pending'}`} />
                    {PLAN_STEP_LABELS[step.step_id] || step.step_id}
                  </h3>
                  <p className="maya-hint">{step.status || 'pending'}</p>
                  {step.reason ? <p className="maya-hint">{step.reason}</p> : null}
                </div>
              ))
            )}
          </div>
        </div>
        <ContinueFooter
          threadId={threadId}
          model={model}
          database={database}
          disabled
          busyLabel={busy ? 'Working…' : undefined}
        />
      </div>
    </div>
  );
}
