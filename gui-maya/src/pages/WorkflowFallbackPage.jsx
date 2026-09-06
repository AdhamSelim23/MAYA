import ContentPanel from "../components/layout/ContentPanel.jsx";
import ContinueButton from "../components/ui/ContinueButton.jsx";
import { HeaderBrand } from "../components/layout/SessionMeta.jsx";

export default function WorkflowFallbackPage({
  title,
  badge,
  children,
  primaryLabel,
  onPrimary,
  primaryDisabled,
  secondaryLabel,
  onSecondary,
}) {
  return (
    <div className="maya-screen">
      <HeaderBrand />
      <div className="maya-page-layout">
        <ContentPanel title={title} badge={badge}>
          {children}
        </ContentPanel>
        <div className="maya-page-footer" style={{ justifyContent: "flex-end" }}>
          {secondaryLabel ? (
            <button type="button" className="maya-btn-ghost" onClick={onSecondary}>
              {secondaryLabel}
            </button>
          ) : null}
          {primaryLabel ? (
            <ContinueButton disabled={primaryDisabled} onClick={onPrimary}>
              {primaryLabel}
            </ContinueButton>
          ) : null}
        </div>
      </div>
    </div>
  );
}
