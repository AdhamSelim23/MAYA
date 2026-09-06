import ContentPanel from "../components/layout/ContentPanel.jsx";
import { HeaderBrand, ContinueFooter } from "../components/layout/SessionMeta.jsx";
import { describePhase, phaseLoadingTitle } from "../utils/phaseLabel.js";

export default function PhaseLoadingPage({
  response,
  threadId,
  model,
  database,
  title: titleOverride,
  detail: detailOverride,
}) {
  const title = titleOverride || phaseLoadingTitle(response);
  const detail = detailOverride || describePhase(response);

  return (
    <div className="maya-screen">
      <HeaderBrand />
      <div className="maya-page-layout">
        <ContentPanel title={title} badge="Please wait">
          <div className="maya-phase-loading" data-tutorial="phase-loading">
            <div className="maya-spinner" />
            <strong>{detail}</strong>
            <p className="maya-hint">
              The next step will appear automatically when ready.
            </p>
          </div>
        </ContentPanel>
        <ContinueFooter
          threadId={threadId}
          model={model}
          database={database}
          disabled
          busyLabel="Working…"
        />
      </div>
    </div>
  );
}
