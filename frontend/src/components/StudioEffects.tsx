"use client";

import { useEffect, useRef } from "react";

const motionQuery = "(min-width: 1051px) and (hover: hover) and (pointer: fine) and (prefers-reduced-motion: no-preference)";

/**
 * Interpolate a small pointer offset on the decorative element itself.
 * React never renders on pointer movement; the frame loop stops once it settles.
 */
function usePointerDepth<T extends HTMLElement>(global: boolean, enabled = true) {
  const element = useRef<T>(null);

  useEffect(() => {
    const node = element.current;
    if (!node || !enabled) return;
    const media = matchMedia(motionQuery);
    let frame = 0;
    let x = 0, y = 0, targetX = 0, targetY = 0;
    let bounds: DOMRect | undefined;
    const eventTarget = global ? window : node;

    function tick() {
      x += (targetX - x) * 0.15;
      y += (targetY - y) * 0.15;
      const settled = Math.abs(targetX - x) + Math.abs(targetY - y) < 0.005;
      if (settled) { x = targetX; y = targetY; }
      node!.style.setProperty("--pointer-x", x.toFixed(3));
      node!.style.setProperty("--pointer-y", y.toFixed(3));
      frame = settled ? 0 : requestAnimationFrame(tick);
    }

    const schedule = () => { if (!frame) frame = requestAnimationFrame(tick); };
    const enter = () => { if (!global) bounds = node.getBoundingClientRect(); };
    const move = (event: Event) => {
      if (!media.matches || document.hidden) return;
      const { clientX, clientY } = event as PointerEvent;
      const rect = global ? undefined : (bounds ??= node.getBoundingClientRect());
      targetX = Math.max(-1, Math.min(1, ((clientX - (rect?.left ?? 0)) / Math.max(1, rect?.width ?? innerWidth)) * 2 - 1));
      targetY = Math.max(-1, Math.min(1, ((clientY - (rect?.top ?? 0)) / Math.max(1, rect?.height ?? innerHeight)) * 2 - 1));
      schedule();
    };
    const reset = () => {
      bounds = undefined;
      targetX = targetY = 0;
      if (media.matches && !document.hidden) schedule();
      else {
        cancelAnimationFrame(frame);
        frame = 0;
        x = y = 0;
        node.style.removeProperty("--pointer-x");
        node.style.removeProperty("--pointer-y");
      }
    };
    eventTarget.addEventListener("pointermove", move, { passive: true });
    node.addEventListener("pointerenter", enter);
    eventTarget.addEventListener("pointerleave", reset);
    window.addEventListener("blur", reset);
    window.addEventListener("resize", reset);
    document.addEventListener("visibilitychange", reset);
    media.addEventListener("change", reset);
    return () => {
      cancelAnimationFrame(frame);
      eventTarget.removeEventListener("pointermove", move);
      node.removeEventListener("pointerenter", enter);
      eventTarget.removeEventListener("pointerleave", reset);
      window.removeEventListener("blur", reset);
      window.removeEventListener("resize", reset);
      document.removeEventListener("visibilitychange", reset);
      media.removeEventListener("change", reset);
      node.style.removeProperty("--pointer-x");
      node.style.removeProperty("--pointer-y");
    };
  }, [global, enabled]);

  return element;
}

export function MangaAtmosphere({ welcome, working }: { welcome: boolean; working: boolean }) {
  const depth = usePointerDepth<HTMLDivElement>(true, welcome);
  return (
    <div ref={depth} className={`manga-atmosphere ${welcome ? "atmosphere-welcome" : "atmosphere-studio"} ${working ? "atmosphere-working" : ""}`} aria-hidden="true">
      <div className="atmosphere-tone" />
      <div className="atmosphere-lines" />
      {welcome && <>
        <div className="floating-manga floating-left">
          <div className="manga-art art-street" />
          <div className="floating-gutter" />
          <div className="manga-art art-detail" />
        </div>
        <div className="floating-manga floating-right">
          <div className="manga-art art-traveler" />
          <div className="floating-gutter" />
          <div className="manga-art art-lantern" />
        </div>
      </>}
    </div>
  );
}

export function MangaSheet({ url }: { url: string }) {
  const depth = usePointerDepth<HTMLSpanElement>(false);
  return (
    <span ref={depth} className="manga-photo">
      <span className="manga-sheet">
        <img src={url} alt="Created manga page" />
        <span className="paper-sheen" aria-hidden="true" />
      </span>
    </span>
  );
}

export function MangaLoadingArt() {
  return (
    <div className="panel-loader" aria-hidden="true">
      {[0, 1, 2, 3].map(panel => (
        <div key={panel} className="sketch-panel"><i /><b /><span /></div>
      ))}
    </div>
  );
}

export function AnimeLoadingArt({ sourceUrl }: { sourceUrl?: string }) {
  return (
    <div className="cinema-loader" aria-hidden="true">
      <div className="cinema-aura" />
      <div className="film-strip">
        <span className="film-perforations" />
        <div className="film-frame">
          {sourceUrl ? <img src={sourceUrl} alt="" /> : <span className="film-placeholder" />}
          <span className="film-play">▷</span>
        </div>
        <span className="film-perforations" />
      </div>
    </div>
  );
}
