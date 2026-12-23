"use client";

import { cloneElement, useEffect, useId, useRef, useState } from "react";
import type { CSSProperties, ReactElement } from "react";
import { createPortal } from "react-dom";
import { MAX_UPLOAD_MB } from "../lib/studio";

export function UploadLimitTooltip({ children }: { children: ReactElement<{ "aria-describedby"?: string }> }) {
  const id = useId();
  const anchor = useRef<HTMLSpanElement>(null);
  const [open, setOpen] = useState(false);
  const [position, setPosition] = useState({ left: 0, top: 0, arrow: 100, below: false });
  useEffect(() => {
    if (!open) return;
    const place = () => {
      const box = anchor.current?.getBoundingClientRect();
      if (!box) return;
      const width = 210, height = 64;
      const left = Math.max(8, Math.min(window.innerWidth - width - 8, box.left + box.width / 2 - width / 2));
      const below = box.top < height + 16;
      setPosition({ left, top: below ? box.bottom + 9 : box.top - height - 9,
        arrow: Math.max(12, Math.min(width - 12, box.left + box.width / 2 - left)), below });
    };
    place();
    window.addEventListener("resize", place);
    window.addEventListener("scroll", place, true);
    return () => { window.removeEventListener("resize", place); window.removeEventListener("scroll", place, true); };
  }, [open]);
  return <span ref={anchor} className="upload-limit-anchor" onMouseEnter={() => setOpen(true)} onMouseLeave={() => setOpen(false)} onFocusCapture={() => setOpen(true)} onBlurCapture={() => setOpen(false)}>
    <span id={id} className="sr-only">PNG/JPG up to {MAX_UPLOAD_MB} MB. PDFs up to 50 MB; 10 imported pages per story.</span>
    <span className="upload-limit-control">{cloneElement(children, { "aria-describedby": id })}</span>
    {open && typeof document !== "undefined" && createPortal(
      <span role="tooltip" className={`upload-limit-tooltip${position.below ? " below" : ""}`} style={{ left: position.left, top: position.top, "--upload-arrow-x": `${position.arrow}px` } as CSSProperties}>
        <strong>Images up to {MAX_UPLOAD_MB} MB</strong><small>PNG/JPG, or PDF up to 50 MB / 10 pages</small>
      </span>, document.body)}
  </span>;
}
