import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

const BRAND_SETTLE_MS = 730;
const MAIN_PAGE_SETTLE_MS = 600;

function findTarget(selector) {
  if (!selector) return null;
  return document.querySelector(`[data-tutorial="${selector}"]`);
}

function getClipContainer(stepId) {
  if (stepId === "main") return null;
  return document.querySelector(".maya-main-content .maya-page-view .maya-panel-body");
}

function isPanelScrollable() {
  return Boolean(document.querySelector(".maya-main-content .maya-panel-body"));
}

function resetTutorialScroll() {
  document.querySelectorAll(".maya-panel-body").forEach((el) => {
    el.scrollTop = 0;
  });
}

function intersectRect(inner, outer) {
  const top = Math.max(inner.top, outer.top);
  const left = Math.max(inner.left, outer.left);
  const right = Math.min(inner.left + inner.width, outer.right);
  const bottom = Math.min(inner.top + inner.height, outer.bottom);
  const width = right - left;
  const height = bottom - top;
  if (width <= 0 || height <= 0) return null;
  return { top, left, width, height };
}

function inflateRect(rect, pad) {
  if (!pad) return rect;
  return {
    top: rect.top - pad,
    left: rect.left - pad,
    width: rect.width + pad * 2,
    height: rect.height + pad * 2,
  };
}

function measureHighlight(el, clipEl, pad = 0) {
  const r = el.getBoundingClientRect();
  if (r.width <= 0 || r.height <= 0) return null;

  let measured = {
    top: r.top,
    left: r.left,
    width: r.width,
    height: r.height,
  };

  if (clipEl?.contains(el)) {
    const clip = clipEl.getBoundingClientRect();
    const clipped = intersectRect(measured, clip);
    if (!clipped) return null;
    measured = clipped;
  }

  return inflateRect(measured, pad);
}

function scheduleSettleRemeasures(callback, stepId) {
  const delays = stepId === "main" ? [MAIN_PAGE_SETTLE_MS, BRAND_SETTLE_MS] : [450];
  return delays.map((ms) => window.setTimeout(callback, ms));
}

export default function TutorialCoach({
  step,
  stepIndex,
  stepCount,
  onContinue,
  onBack,
  canGoBack = false,
  onExit,
  sideMenuOpen = false,
}) {
  const [rects, setRects] = useState([]);
  const observedRef = useRef([]);

  const measure = useCallback(() => {
    if (!step?.highlights?.length) {
      setRects([]);
      return;
    }
    const clipEl = getClipContainer(step.id);
    const next = [];
    for (const hl of step.highlights) {
      const el = findTarget(hl.target);
      if (!el) continue;
      const pad = hl.variant === "callout" ? 4 : 0;
      const box = measureHighlight(el, clipEl, pad);
      if (!box) continue;
      next.push({
        key: hl.target,
        label: hl.label || "",
        variant: hl.variant || "",
        ...box,
      });
    }
    setRects(next);
  }, [step]);

  useLayoutEffect(() => {
    if (isPanelScrollable()) {
      const first = step?.highlights?.[0];
      const el = first ? findTarget(first.target) : null;
      el?.scrollIntoView({ behavior: "smooth", block: "nearest", inline: "nearest" });
    } else {
      resetTutorialScroll();
    }

    measure();
    const raf = requestAnimationFrame(() => {
      measure();
      requestAnimationFrame(measure);
    });

    const pageView = document.querySelector(".maya-main-content .maya-page-view");
    const onMotionEnd = () => measure();
    pageView?.addEventListener("animationend", onMotionEnd);
    pageView?.addEventListener("transitionend", onMotionEnd);

    const brandLayer = document.querySelector(".maya-brand-layer");
    brandLayer?.addEventListener("transitionend", onMotionEnd);

    const settleTimers = scheduleSettleRemeasures(measure, step?.id);

    return () => {
      cancelAnimationFrame(raf);
      pageView?.removeEventListener("animationend", onMotionEnd);
      pageView?.removeEventListener("transitionend", onMotionEnd);
      brandLayer?.removeEventListener("transitionend", onMotionEnd);
      settleTimers.forEach((id) => window.clearTimeout(id));
    };
  }, [measure, step?.id]);

  useEffect(() => {
    observedRef.current.forEach((ro) => ro.disconnect());
    observedRef.current = [];

    for (const hl of step?.highlights || []) {
      const el = findTarget(hl.target);
      if (!el || typeof ResizeObserver === "undefined") continue;
      const ro = new ResizeObserver(() => measure());
      ro.observe(el);
      observedRef.current.push(ro);
    }

    const clipEl = getClipContainer(step?.id);
    if (clipEl && typeof ResizeObserver !== "undefined") {
      const clipRo = new ResizeObserver(() => measure());
      clipRo.observe(clipEl);
      observedRef.current.push(clipRo);
    }

    const pageView = document.querySelector(".maya-main-content .maya-page-view");
    if (pageView && typeof ResizeObserver !== "undefined") {
      const pageRo = new ResizeObserver(() => measure());
      pageRo.observe(pageView);
      observedRef.current.push(pageRo);
    }

    const scrollRoots = document.querySelectorAll(".maya-main-content .maya-panel-body");

    window.addEventListener("resize", measure);
    for (const root of scrollRoots) {
      root.addEventListener("scroll", measure, { passive: true });
    }

    return () => {
      observedRef.current.forEach((ro) => ro.disconnect());
      observedRef.current = [];
      window.removeEventListener("resize", measure);
      for (const root of scrollRoots) {
        root.removeEventListener("scroll", measure);
      }
    };
  }, [measure, step?.id]);

  if (!step) return null;

  const isLast = stepIndex >= stepCount - 1;

  const coach = (
    <div
      className={`maya-tutorial-coach${sideMenuOpen ? " maya-tutorial-coach--side-menu-open" : ""}`}
      aria-live="polite"
    >
      {rects.map((r) => (
        <div
          key={r.key}
          className={`maya-tutorial-spotlight${
            r.variant === "callout" ? " maya-tutorial-spotlight--callout" : ""
          }${
            r.variant !== "callout" && r.height < 60
              ? " maya-tutorial-spotlight--label-above"
              : ""
          }`}
          style={{
            top: r.top,
            left: r.left,
            width: r.width,
            height: r.height,
          }}
        >
          {r.label ? (
            <span className="maya-tutorial-spotlight-label">{r.label}</span>
          ) : null}
        </div>
      ))}
      <div className="maya-tutorial-card">
        <p className="maya-tutorial-step-count">
          Tutorial · Step {stepIndex + 1} of {stepCount}
        </p>
        <h2 className="maya-tutorial-card-title">{step.title}</h2>
        <p className="maya-tutorial-card-body">{step.body}</p>
        <div className="maya-tutorial-card-actions">
          <button type="button" className="maya-btn-ghost" onClick={onExit}>
            Exit tutorial
          </button>
          <div className="maya-tutorial-card-nav">
            <button
              type="button"
              className="maya-btn-secondary"
              disabled={!canGoBack}
              onClick={onBack}
            >
              Back
            </button>
            <button type="button" className="maya-btn-primary" onClick={onContinue}>
              {isLast ? "Finish" : "Continue"}
            </button>
          </div>
        </div>
      </div>
    </div>
  );

  return createPortal(coach, document.body);
}
