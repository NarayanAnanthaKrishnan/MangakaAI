"use client";

import { useCallback, useEffect, useId, useRef, useState } from "react";
import type { KeyboardEvent, PointerEvent } from "react";
import photoToManga from "../../../tabs/photo to manga.jpg";
import shonenBattle from "../../../tabs/shonen battle.jpg";
import shojoRomance from "../../../tabs/shojo romance.jpg";
import horror from "../../../tabs/horror.jpg";
import mecha from "../../../tabs/Mecha.jpg";

export interface GenreShowcaseItem {
  id: string;
  genre: string;
  prompt: string;
  imageUrl?: string;
  stylePreset?: "shonen" | "cozy" | "seinen" | "classic";
  usesReference?: boolean;
}

export interface GenreShowcaseSectionProps {
  items?: GenreShowcaseItem[];
  initialGenreId?: string;
  onUsePrompt?: (item: GenreShowcaseItem) => void;
}

export const genreShowcaseItems: GenreShowcaseItem[] = [
  { id: "photo-to-manga", genre: "Photo to manga", imageUrl: photoToManga.src, stylePreset: "classic", usesReference: true, prompt: "Redraw this photo as a black and white manga panel. Keep the same woman, raincoat, bicycle and alley. Add screentones on the wet pavement and speed lines behind the bike." },
  { id: "shonen-battle", genre: "Shonen battle", imageUrl: shonenBattle.src, stylePreset: "shonen", prompt: 'Shonen manga page: a white-haired hero leaps off a Tokyo rooftop with a lightning fist while an oni demon raises a spiked club. Big "BOOM" sound effect.' },
  { id: "shojo-romance", genre: "Shojo romance", imageUrl: shojoRomance.src, stylePreset: "cozy", prompt: 'Shojo manga page: a girl with an umbrella waits at a rainy train crossing, a boy runs up with a gift, close-up of her blushing face. Speech bubble: "You came back."' },
  { id: "horror", genre: "Horror", imageUrl: horror.src, stylePreset: "seinen", prompt: "Seinen horror manga page: a woman with a flashlight in an abandoned hospital corridor, a pale long-haired figure at the far end, a cracked doll face on the floor." },
  { id: "mecha", genre: "Mecha", imageUrl: mecha.src, stylePreset: "shonen", prompt: "Mecha manga splash page: a battle-scarred giant robot kneels in a ruined coastal city at dawn with its pilot standing on its palm, cockpit close-up below." },
];

const styleLabels = { shonen: "Shonen Action", cozy: "Cozy Slice of Life", seinen: "Dark Seinen", classic: "Classic B&W" };
const SLIDE_INTERVAL_MS = 4500;
const genreSymbols: Record<string, string> = {
  "photo-to-manga": "M3 7h4l2-3h6l2 3h4v14H3z M16 14a4 4 0 1 1-8 0 4 4 0 0 1 8 0z",
  "shonen-battle": "M14 2 4 14h7l-1 8 10-13h-7z",
  "shojo-romance": "M12 21 4 13C-2 7 6 0 12 7 18 0 26 7 20 13z",
  horror: "M4 21V10a8 8 0 0 1 16 0v11l-4-3-4 3-4-3z M9 10v2 M15 10v2 M10 16h4",
  mecha: "M5 6h14l2 5-2 9H5l-2-9z M12 2v4 M3 11H1v6h3 M21 11h2v6h-3 M7 12h3 M14 12h3 M9 17h6",
};

function GenreArtwork({ item, thumbnail = false }: { item: GenreShowcaseItem; thumbnail?: boolean }) {
  const [failedUrl, setFailedUrl] = useState<string>();
  const hasImage = Boolean(item.imageUrl && item.imageUrl !== failedUrl);

  return (
    <div aria-hidden="true" className={`genre-art overflow-hidden ${thumbnail ? "relative h-7 w-7 shrink-0 rounded-md" : "absolute inset-0"}`}>
      {hasImage ? <>
        <img src={item.imageUrl} alt="" draggable={false} loading="lazy" className={`absolute inset-0 h-full w-full object-cover ${thumbnail ? "genre-art-thumbnail" : "genre-art-backdrop"}`} onError={()=>setFailedUrl(item.imageUrl)} />
        {!thumbnail && <img src={item.imageUrl} alt="" draggable={false} loading="lazy" className="genre-art-sheet absolute object-contain" onError={()=>setFailedUrl(item.imageUrl)} />}
      </> : <>
        <div className="genre-art-panels absolute inset-0" />
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" strokeLinejoin="round" className={thumbnail ? "absolute inset-[18%] h-[64%] w-[64%]" : "genre-art-symbol absolute h-32 w-32 sm:h-40 sm:w-40"}>
          <path d={genreSymbols[item.id] ?? "M3 3h18v18H3z M3 12h18 M12 3v18"} />
        </svg>
        {!thumbnail && <span className="genre-art-label absolute left-4 top-4 rounded-md px-2.5 py-1 text-xs font-semibold">Illustrated preview</span>}
      </>}
    </div>
  );
}

function scrollBehavior(): ScrollBehavior {
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth";
}

function centerChild(container: HTMLElement, child: HTMLElement, behavior: ScrollBehavior) {
  const outer = container.getBoundingClientRect();
  const inner = child.getBoundingClientRect();
  container.scrollTo({ left: container.scrollLeft + inner.left + inner.width / 2 - outer.left - outer.width / 2, behavior });
}

export function GenreShowcaseSection({ items = genreShowcaseItems, initialGenreId, onUsePrompt }: GenreShowcaseSectionProps) {
  const headingId = useId();
  const [selectedId, setSelectedId] = useState(initialGenreId ?? items[0]?.id);
  const activeIndex = Math.max(0, items.findIndex(item => item.id === selectedId));
  const [expandedIds, setExpandedIds] = useState<string[]>([]);
  const [copyStatus, setCopyStatus] = useState<{ id: string; success: boolean }>();
  const [playing, setPlaying] = useState(true);
  const [reducedMotion, setReducedMotion] = useState(false);
  const [inView, setInView] = useState(false);
  const [pageVisible, setPageVisible] = useState(true);
  const [hovered, setHovered] = useState(false);
  const [focused, setFocused] = useState(false);
  const [scrolling, setScrolling] = useState(false);
  const [touching, setTouching] = useState(false);
  const tabs = useRef<HTMLDivElement>(null);
  const track = useRef<HTMLDivElement>(null);
  const scrollTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const copyTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const copyAttempt = useRef(0);
  const drag = useRef<{ x: number; left: number; pointerId: number; moved: boolean } | null>(null);

  const select = useCallback((index: number, behavior = scrollBehavior()) => {
    const item = items[index];
    const container = track.current;
    const slide = container?.children[index] as HTMLElement | undefined;
    if (!item || !container || !slide) return;
    setSelectedId(item.id);
    centerChild(container, slide, behavior);
  }, [items]);

  useEffect(() => {
    const media = window.matchMedia("(prefers-reduced-motion: reduce)");
    const syncMotion = () => setReducedMotion(media.matches);
    const syncVisibility = () => setPageVisible(!document.hidden);
    syncMotion();
    syncVisibility();
    media.addEventListener("change", syncMotion);
    document.addEventListener("visibilitychange", syncVisibility);
    return () => {
      media.removeEventListener("change", syncMotion);
      document.removeEventListener("visibilitychange", syncVisibility);
    };
  }, []);

  useEffect(() => {
    const container = track.current;
    if (!container) return;
    const observer = new IntersectionObserver(([entry]) => setInView(entry.isIntersecting && entry.intersectionRatio >= .15), { threshold: .15 });
    observer.observe(container);
    return () => observer.disconnect();
  }, [items.length]);

  useEffect(() => {
    if (!playing || reducedMotion || !inView || !pageVisible || hovered || focused || scrolling || touching || items.length < 2) return;
    const timer = setTimeout(() => select((activeIndex + 1) % items.length), SLIDE_INTERVAL_MS);
    return () => clearTimeout(timer);
  }, [playing, reducedMotion, inView, pageVisible, hovered, focused, scrolling, touching, items.length, activeIndex, select]);

  useEffect(() => {
    const container = track.current;
    const index = Math.max(0, items.findIndex(item => item.id === initialGenreId));
    const slide = container?.children[index] as HTMLElement | undefined;
    if (container && slide) {
      setSelectedId(items[index].id);
      centerChild(container, slide, "instant");
    }
    return () => { clearTimeout(scrollTimer.current); clearTimeout(copyTimer.current); copyAttempt.current++; };
  }, [initialGenreId, items]);

  useEffect(() => {
    const container = tabs.current;
    const tab = container?.children[activeIndex] as HTMLElement | undefined;
    if (container && tab) centerChild(container, tab, scrollBehavior());
  }, [activeIndex]);

  function syncSelection() {
    const container = track.current;
    if (!container || drag.current?.moved) return;
    const center = container.getBoundingClientRect().left + container.clientWidth / 2;
    let nearest = 0;
    let distance = Infinity;
    Array.from(container.children).forEach((slide, index) => {
      const rect = slide.getBoundingClientRect();
      const nextDistance = Math.abs(rect.left + rect.width / 2 - center);
      if (nextDistance < distance) { distance = nextDistance; nearest = index; }
    });
    if (items[nearest]) setSelectedId(items[nearest].id);
  }

  function onScroll() {
    setScrolling(true);
    clearTimeout(scrollTimer.current);
    scrollTimer.current = setTimeout(() => {
      syncSelection();
      setScrolling(false);
    }, 120);
  }

  function onTabKey(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    const next = event.key === "ArrowRight" ? (index + 1) % items.length : event.key === "ArrowLeft" ? (index + items.length - 1) % items.length : event.key === "Home" ? 0 : event.key === "End" ? items.length - 1 : undefined;
    if (next === undefined) return;
    event.preventDefault();
    select(next);
    (tabs.current?.children[next] as HTMLElement | undefined)?.focus({ preventScroll: true });
  }

  function startDrag(event: PointerEvent<HTMLDivElement>) {
    if (event.pointerType !== "mouse" || event.button !== 0 || (event.target as HTMLElement).closest("button, a")) return;
    drag.current = { x: event.clientX, left: event.currentTarget.scrollLeft, pointerId: event.pointerId, moved: false };
  }

  function moveDrag(event: PointerEvent<HTMLDivElement>) {
    const state = drag.current;
    if (!state || state.pointerId !== event.pointerId) return;
    const delta = event.clientX - state.x;
    if (!state.moved && Math.abs(delta) < 6) return;
    if (!state.moved) {
      state.moved = true;
      event.currentTarget.setPointerCapture(event.pointerId);
      event.currentTarget.dataset.dragging = "true";
    }
    event.preventDefault();
    event.currentTarget.scrollLeft = state.left - delta;
  }

  function endDrag(event: PointerEvent<HTMLDivElement>) {
    if (drag.current?.pointerId !== event.pointerId) return;
    drag.current = null;
    delete event.currentTarget.dataset.dragging;
    if (event.currentTarget.hasPointerCapture(event.pointerId)) event.currentTarget.releasePointerCapture(event.pointerId);
    onScroll();
  }

  async function copyPrompt(item: GenreShowcaseItem) {
    const attempt = ++copyAttempt.current;
    clearTimeout(copyTimer.current);
    let success = false;
    try { await navigator.clipboard.writeText(item.prompt); success = true; } catch { /* Clipboard access can be denied. */ }
    if (attempt !== copyAttempt.current) return;
    setCopyStatus({ id: item.id, success });
    copyTimer.current = setTimeout(() => setCopyStatus(undefined), 2000);
  }

  if (!items.length) return null;

  return (
    <section aria-labelledby={headingId} className="relative mx-auto max-w-6xl px-2 pb-20 pt-10 sm:px-6 lg:pb-24 lg:pt-12"
      onFocusCapture={event=>setFocused(!(event.target as HTMLElement).closest("[data-slideshow-control]"))}
      onBlurCapture={event=>{if(!event.currentTarget.contains(event.relatedTarget))setFocused(false);}}>
      <header className="px-4 text-center">
        <h2 id={headingId} className="text-3xl font-semibold! tracking-tight sm:text-4xl lg:text-5xl">Every Genre in Between</h2>
        <p className="mx-auto! mt-4! max-w-xl text-base leading-relaxed text-[var(--muted)]">From photo-to-manga to shonen battles, slice-of-life, and mecha—choose a style to try.</p>
      </header>
      <div ref={tabs} role="tablist" aria-label="Manga genres" className="genre-tabs mx-auto mt-8 flex w-max max-w-full gap-2 overflow-x-auto p-2 sm:gap-3" onPointerEnter={event=>{if(event.pointerType==="mouse")setHovered(true);}} onPointerLeave={event=>{if(event.pointerType==="mouse")setHovered(false);}}>
        {items.map((item, index) => (
          <button key={item.id} id={`${headingId}-tab-${index}`} type="button" role="tab" aria-selected={index === activeIndex} aria-controls={`${headingId}-panel-${index}`} tabIndex={index === activeIndex ? 0 : -1} onClick={()=>select(index)} onKeyDown={event=>onTabKey(event,index)} className="genre-tab flex shrink-0 items-center gap-2 whitespace-nowrap rounded-full border px-3 py-2 text-sm! font-semibold! backdrop-blur-md">
            <GenreArtwork item={item} thumbnail />{item.genre}
          </button>
        ))}
      </div>
      <div className="relative mt-5" onPointerEnter={event=>{if(event.pointerType==="mouse")setHovered(true);}} onPointerLeave={event=>{if(event.pointerType==="mouse")setHovered(false);}}>
        <div ref={track} className="genre-track flex snap-x snap-mandatory items-stretch gap-3 overflow-x-auto py-5 sm:gap-5" onScroll={onScroll} onPointerDown={event=>{setTouching(true);startDrag(event);}} onPointerMove={moveDrag} onPointerUp={event=>{setTouching(false);endDrag(event);}} onPointerCancel={event=>{setTouching(false);endDrag(event);}} onLostPointerCapture={event=>{setTouching(false);endDrag(event);}} onPointerLeave={event=>{ if (!drag.current?.moved) {setTouching(false);endDrag(event);} }}>
          {items.map((item, index) => {
            const selected = index === activeIndex;
            const expanded = expandedIds.includes(item.id);
            const copied = copyStatus?.id === item.id ? copyStatus : undefined;
            return (
              <div key={item.id} id={`${headingId}-panel-${index}`} role="tabpanel" aria-labelledby={`${headingId}-tab-${index}`} aria-hidden={!selected} inert={!selected} className="genre-slide relative flex shrink-0 snap-center transition duration-300" data-active={selected}>
                <article className="relative isolate flex min-h-[26rem] w-full flex-col justify-end overflow-hidden rounded-2xl border border-[var(--line)] shadow-lg sm:min-h-[29rem]">
                  <GenreArtwork item={item} />
                  <div className="genre-slide-scrim pointer-events-none absolute inset-0" />
                  <div className="genre-slide-copy relative px-5 pb-6 text-white sm:px-8 sm:pb-8">
                    <div className="mb-3 flex flex-wrap items-center gap-2 sm:gap-3">
                      <h3 className="text-2xl font-semibold! sm:text-3xl">{item.genre}</h3>
                      {item.stylePreset && <span className="rounded-full border border-white/35 bg-black/45 px-2.5 py-1 text-xs text-white">{styleLabels[item.stylePreset]}</span>}
                    </div>
                    <p className={`text-sm leading-relaxed text-white/90 sm:text-base ${expanded ? "" : "line-clamp-2"}`}>{item.prompt}</p>
                    {item.prompt.length > 100 && <button type="button" aria-expanded={expanded} className="mt-1 text-sm! font-semibold! text-white underline underline-offset-4" onClick={()=>setExpandedIds(old=>expanded ? old.filter(id=>id!==item.id) : [...old,item.id])}>{expanded ? "Show less" : "Show more"}</button>}
                    {item.usesReference && <p className="mt-2! text-xs text-white/90">Use with a reference photo.</p>}
                    <div className="mt-5 flex flex-wrap items-center gap-3">
                      <button type="button" className="primary" onClick={()=>onUsePrompt?.(item)} disabled={!onUsePrompt}>Try this prompt <span aria-hidden="true">→</span></button>
                      <button type="button" className="genre-copy inline-flex items-center gap-2 rounded-lg border border-white/50 bg-black/40 px-3 py-2.5 text-sm! font-semibold! text-white" onClick={()=>void copyPrompt(item)}>
                        {copied?.success && <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className="h-4 w-4"><path d="m5 12 5 5L19 7" /></svg>}
                        {copied ? copied.success ? "Copied" : "Copy failed — retry" : "Copy prompt"}
                      </button>
                    </div>
                  </div>
                </article>
              </div>
            );
          })}
        </div>
        <div className="mt-3 flex justify-center gap-3 sm:mt-0">
          <button type="button" aria-label="Previous genre" className="genre-arrow sm:absolute sm:left-3 sm:top-1/2 sm:-translate-y-1/2" disabled={activeIndex === 0} onClick={()=>select(activeIndex-1)}>‹</button>
          <button type="button" aria-label="Next genre" className="genre-arrow sm:absolute sm:right-3 sm:top-1/2 sm:-translate-y-1/2" disabled={activeIndex === items.length-1} onClick={()=>select(activeIndex+1)}>›</button>
        </div>
      </div>
      {items.length > 1 && !reducedMotion && <div className="mt-4 flex justify-center">
        <button type="button" data-slideshow-control className="genre-playback inline-flex items-center gap-2 rounded-full border border-[var(--line)] bg-[var(--white)] px-3 py-1.5 text-xs! font-semibold! text-[var(--muted)]" onClick={()=>setPlaying(old=>!old)}>
          <svg aria-hidden="true" viewBox="0 0 24 24" fill="currentColor" className="h-3.5 w-3.5"><path d={playing ? "M7 5h3v14H7zm7 0h3v14h-3z" : "m8 5 12 7L8 19z"}/></svg>
          {playing ? "Pause slideshow" : "Play slideshow"}
        </button>
      </div>}
      <p role="status" className="sr-only">{copyStatus ? copyStatus.success ? "Prompt copied to clipboard." : "Clipboard access failed. Try copying again." : ""}</p>
    </section>
  );
}
