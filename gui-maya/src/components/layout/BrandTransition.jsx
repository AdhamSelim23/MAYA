import {
  createContext,
  useContext,
  useLayoutEffect,
  useRef,
} from "react";

const BrandContext = createContext(null);

const TRANSITION_MS = 650;
const EASING = "cubic-bezier(0.4, 0, 0.2, 1)";

export function BrandTransitionProvider({ mode, children }) {
  const mainAnchorRef = useRef(null);
  const headerAnchorRef = useRef(null);
  const containerRef = useRef(null);

  return (
    <BrandContext.Provider
      value={{ mode, mainAnchorRef, headerAnchorRef, containerRef }}
    >
      {children}
    </BrandContext.Provider>
  );
}

export function useBrandTransition() {
  const value = useContext(BrandContext);
  if (!value) {
    throw new Error("useBrandTransition must be used within BrandTransitionProvider");
  }
  return value;
}

export function BrandLayer() {
  const { mode, mainAnchorRef, headerAnchorRef, containerRef } = useBrandTransition();
  const layerRef = useRef(null);
  const prevRectRef = useRef(null);

  useLayoutEffect(() => {
    const container = containerRef.current;
    const layer = layerRef.current;
    if (!container || !layer) return;

    let cancelled = false;

    function getAnchor() {
      return mode === "main" ? mainAnchorRef.current : headerAnchorRef.current;
    }

    function applyPosition(animateFromPrevious) {
      const anchor = getAnchor();
      if (!anchor || cancelled) return false;

      const containerRect = container.getBoundingClientRect();
      const anchorRect = anchor.getBoundingClientRect();

      const next = {
        top: anchorRect.top - containerRect.top,
        left: anchorRect.left - containerRect.left,
        width: anchorRect.width,
        height: anchorRect.height,
        mode,
      };

      const prev = prevRectRef.current;

      layer.style.top = `${next.top}px`;
      layer.style.left = `${next.left}px`;
      layer.style.width = `${next.width}px`;
      layer.style.height = `${next.height}px`;

      if (animateFromPrevious && prev && prev.mode !== mode) {
        const dx = prev.left - next.left;
        const dy = prev.top - next.top;
        const scaleX = prev.width / Math.max(next.width, 1);
        const scaleY = prev.height / Math.max(next.height, 1);

        layer.style.transition = "none";
        layer.style.transform = `translate(${dx}px, ${dy}px) scale(${scaleX}, ${scaleY})`;
        layer.style.transformOrigin = "top left";

        requestAnimationFrame(() => {
          requestAnimationFrame(() => {
            if (cancelled) return;
            layer.style.transition = `transform ${TRANSITION_MS}ms ${EASING}`;
            layer.style.transform = "translate(0, 0) scale(1)";
          });
        });
      } else if (prev && prev.mode === mode) {
        layer.style.transition = `top ${TRANSITION_MS}ms ${EASING}, left ${TRANSITION_MS}ms ${EASING}, width ${TRANSITION_MS}ms ${EASING}, height ${TRANSITION_MS}ms ${EASING}`;
        layer.style.transform = "translate(0, 0) scale(1)";
      } else {
        layer.style.transition = "none";
        layer.style.transform = "translate(0, 0) scale(1)";
      }

      prevRectRef.current = next;
      return true;
    }

    function run(animateFromPrevious) {
      if (applyPosition(animateFromPrevious)) return;
      requestAnimationFrame(() => run(animateFromPrevious));
    }

    run(true);

    const observer = new ResizeObserver(() => {
      applyPosition(false);
    });
    observer.observe(container);
    const anchor = getAnchor();
    if (anchor) observer.observe(anchor);

    const settleTimer = window.setTimeout(() => {
      applyPosition(false);
    }, TRANSITION_MS + 80);

    return () => {
      cancelled = true;
      window.clearTimeout(settleTimer);
      observer.disconnect();
    };
  }, [mode, mainAnchorRef, headerAnchorRef, containerRef]);

  return (
    <div
      ref={layerRef}
      className={`maya-brand-layer maya-brand-layer--${mode}`}
      aria-hidden="true"
    >
      <div className="maya-brand-visual">
        <img
          src="/brand/text_logo_black.png"
          alt=""
          className="maya-brand-img maya-brand-img--light"
        />
        <img
          src="/brand/text_logo_white.png"
          alt=""
          className="maya-brand-img maya-brand-img--dark"
        />
      </div>
    </div>
  );
}
