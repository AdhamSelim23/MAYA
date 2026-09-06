import ContinueButton from "../ui/ContinueButton.jsx";
import { useBrandTransition } from "./BrandTransition.jsx";

export default function SessionMeta({ threadId, model, database, action }) {
  return (
    <div className="maya-page-footer">
      <div className="maya-meta-box">
        <p>
          Current Thread id: <span className="maya-meta-value">{threadId || "—"}</span>
        </p>
        <p>
          Database: <span className="maya-meta-value">{database || "—"}</span>
        </p>
        <p>
          Model: <span className="maya-meta-value">{model || "—"}</span>
        </p>
      </div>
      {action}
    </div>
  );
}

export function HeaderBrand() {
  const { headerAnchorRef } = useBrandTransition();
  return <div ref={headerAnchorRef} className="maya-header-logo" aria-hidden="true" />;
}

export function ContinueFooter({
  threadId,
  model,
  database,
  disabled,
  busyLabel,
  onContinue,
  type = "button",
}) {
  return (
    <SessionMeta
      threadId={threadId}
      model={model}
      database={database}
      action={
        <ContinueButton type={type} disabled={disabled} onClick={onContinue}>
          {disabled && busyLabel ? busyLabel : "Ready to continue >"}
        </ContinueButton>
      }
    />
  );
}
