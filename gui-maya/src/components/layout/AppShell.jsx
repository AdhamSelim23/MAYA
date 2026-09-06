import Sidebar from "./Sidebar.jsx";
import { BrandLayer, useBrandTransition } from "./BrandTransition.jsx";

export default function AppShell({
  children,
  onOpenSettings,
  onOpenMcp,
  isLanding,
  showCancelRun,
  onCancelRun,
  llmReady = false,
  databaseReady = false,
}) {
  const { containerRef } = useBrandTransition();

  return (
    <div className="maya-app">
      <Sidebar
        onOpenSettings={onOpenSettings}
        onOpenMcp={onOpenMcp}
        showCancelRun={showCancelRun}
        onCancelRun={onCancelRun}
        llmReady={llmReady}
        databaseReady={databaseReady}
      />
      <main
        className={`maya-main${isLanding ? " maya-main--landing" : ""}`}
        ref={containerRef}
      >
        <BrandLayer />
        {children}
      </main>
    </div>
  );
}
