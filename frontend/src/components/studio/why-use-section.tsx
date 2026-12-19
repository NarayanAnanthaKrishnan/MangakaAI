"use client";

import { useId, useState } from "react";
import shonenBattle from "../../../tabs/shonen battle.jpg";
import photoToManga from "../../../tabs/photo to manga.jpg";
import mecha from "../../../tabs/Mecha.jpg";

export interface FeatureRowItem {
  id: "plain-english" | "consistent-cast" | "branching-edits" | "manga-to-anime" | string;
  eyebrow: string;
  title: string;
  body: string;
  ctaLabel: string;
  badge?: string;
  imageUrl?: string;
}

export interface WhyUseSectionProps {
  features?: FeatureRowItem[];
  onAction?: (id: string) => void;
}

export const whyUseFeatures: FeatureRowItem[] = [
  {
    id: "plain-english",
    eyebrow: "ZERO PROMPT JARGON",
    title: "Just Write the Scene—We Handle the Craft",
    body: "No need to memorize model names, ratios, or arcane keywords. Describe a rooftop clash or a quiet rainy morning in plain English, pick a vibe if you want, and let Auto Mode pace the panels, ink work, and speech bubbles.",
    ctaLabel: "Pitch a Scene",
    badge: "Auto Mode",
    imageUrl: shonenBattle.src,
  },
  {
    id: "consistent-cast",
    eyebrow: "YOUR STORY'S CAST",
    title: "Characters That Stay Recognizable",
    body: "Drop in a reference photo or save a character right from a generated page. Your cast's hair, outfits, and signature details carry over from panel to panel—and straight into animation.",
    ctaLabel: "Add a Reference",
    badge: "Story Cast",
    imageUrl: photoToManga.src,
  },
  {
    id: "branching-edits",
    eyebrow: "ITERATE WITHOUT FEAR",
    title: "Tweak, Branch, and Never Lose a Good Take",
    body: "Want heavier rain, a sharper angle, or a different ending? Refine in natural language or try another take while keeping every earlier manga and anime version neatly saved and one click away.",
    ctaLabel: "Try a Quick Prompt",
    badge: "Version History",
    imageUrl: photoToManga.src,
  },
  {
    id: "manga-to-anime",
    eyebrow: "STILL INK TO MOTION",
    title: "Bring Any Page to Life in One Click",
    body: "Whether you generated your manga here or uploaded your own artwork, turn the full page into a cinematic anime clip—then preview them side by side and download both PNG and MP4.",
    ctaLabel: "Upload Your Manga",
    badge: "Manga → Anime",
    imageUrl: mecha.src,
  },
];

function MangaSample({ imageUrl, crop = false }: { imageUrl?: string; crop?: boolean }) {
  const [failedUrl, setFailedUrl] = useState<string>();
  return (
    <div className="feature-manga relative h-full min-h-0 w-full overflow-hidden rounded-sm border border-[var(--line-strong)]">
      {imageUrl && imageUrl !== failedUrl ? (
        <img src={imageUrl} alt="" loading="lazy" draggable={false} onError={()=>setFailedUrl(imageUrl)} className={`block h-full w-full ${crop ? "feature-manga-crop object-cover" : "object-contain"}`} />
      ) : (
        <div className="grid h-full grid-cols-2 grid-rows-2 gap-1 bg-[var(--white)] p-1">
          {[0, 1, 2, 3].map(panel=><div key={panel} className="feature-wire-panel border border-[var(--line-strong)]" />)}
        </div>
      )}
    </div>
  );
}

function FeatureVisual({ feature }: { feature: FeatureRowItem }) {
  return (
    <div className="relative isolate min-w-0">
      <div aria-hidden="true" className="how-it-works-glow pointer-events-none absolute -inset-10 -z-10" />
      <div aria-hidden="true" className="feature-frame relative aspect-[16/10] overflow-hidden rounded-2xl border shadow-lg backdrop-blur-md transition duration-300 motion-safe:hover:-translate-y-0.5">
        <div className="feature-halftone pointer-events-none absolute inset-0" />
        <div className="absolute inset-x-3 top-3 flex items-center justify-between gap-2 sm:inset-x-5 sm:top-5">
          {feature.badge && <span className="feature-badge rounded-full border px-2.5 py-1 text-[10px] font-semibold sm:text-xs">{feature.badge}</span>}
          <span className="ml-auto rounded-md bg-[var(--surface-raised)] px-2 py-1 text-[10px] font-medium text-[var(--muted)]">Illustrative preview</span>
        </div>
        <div className="absolute inset-x-4 bottom-4 top-12 sm:inset-x-8 sm:bottom-8 sm:top-16">
          {feature.id === "plain-english" ? (
            <div className="grid h-full grid-cols-[1fr_1fr] items-center gap-3 sm:gap-6">
              <div className="feature-mini-card relative rounded-lg border p-3 shadow-md sm:p-5">
                <p className="text-[10px] font-semibold text-[var(--red)] sm:text-xs">Story prompt</p>
                <p className="mt-2! text-xs leading-relaxed sm:text-base">A white-haired hero faces an oni on a Tokyo rooftop.</p>
                <div className="mt-3 flex items-center gap-2 border-t border-[var(--line)] pt-2 text-[10px] font-semibold sm:text-xs"><span className="rounded-full bg-[var(--accent-soft)] px-2 py-1">Auto</span><span className="ml-auto text-[var(--red)]">→</span></div>
              </div>
              <div className="feature-mini-card h-full min-h-0 rounded-lg border p-1.5 shadow-md sm:p-2.5"><MangaSample imageUrl={feature.imageUrl} /></div>
            </div>
          ) : feature.id === "consistent-cast" ? (
            <div className="grid h-full grid-cols-[.8fr_1.2fr] items-center gap-3 sm:gap-5">
              <div className="feature-mini-card flex h-full min-h-0 flex-col rounded-xl border p-2.5 shadow-md sm:p-4">
                <div className="min-h-0 flex-1"><MangaSample imageUrl={feature.imageUrl} crop /></div>
                <div className="mt-2 flex items-center gap-2 text-[10px] font-semibold sm:text-xs"><span className="grid h-5 w-5 shrink-0 place-items-center rounded-full bg-[var(--accent-soft)] text-[var(--red)]">✓</span>Character reference</div>
              </div>
              <div className="feature-mini-card flex h-full min-h-0 flex-col rounded-lg border p-2 shadow-md sm:p-3"><div className="min-h-0 flex-1"><MangaSample imageUrl={feature.imageUrl} /></div><span className="mt-2 text-center text-[10px] font-medium text-[var(--muted)] sm:text-xs">Story page</span></div>
            </div>
          ) : feature.id === "branching-edits" ? (
            <div className="grid h-full grid-cols-3 items-center gap-2 sm:gap-4">
              {["Original", "Add rain", "New take"].map((label,index)=>(
                <div key={label} className={`feature-mini-card relative flex h-4/5 min-h-0 flex-col rounded-lg border p-1.5 sm:p-2.5 ${index===1 ? "feature-selected shadow-lg" : "shadow-sm"}`}>
                  <div className={`min-h-0 flex-1 ${index===0 ? "contrast-75" : index===2 ? "contrast-125" : ""}`}><MangaSample imageUrl={feature.imageUrl} /></div>
                  <span className="mt-2 truncate text-center text-[10px] font-semibold sm:text-xs">{label}</span>
                  {index===1 && <span className="absolute -right-1 -top-1 grid h-5 w-5 place-items-center rounded-full bg-[var(--red)] text-xs text-[var(--accent-ink)]">✓</span>}
                </div>
              ))}
            </div>
          ) : feature.id === "manga-to-anime" ? (
            <div className="grid h-full grid-cols-[.75fr_1.25fr] items-center gap-3 sm:gap-5">
              <div className="feature-mini-card flex h-full min-h-0 flex-col rounded-lg border p-1.5 shadow-md sm:p-3"><div className="min-h-0 flex-1"><MangaSample imageUrl={feature.imageUrl} /></div><span className="mt-2 text-center text-[10px] font-semibold sm:text-xs">Manga</span></div>
              <div className="feature-mini-card rounded-lg border p-2.5 shadow-md sm:p-3">
                <div className="feature-film relative aspect-video overflow-hidden rounded-md border border-[var(--line-strong)]">
                  <MangaSample imageUrl={feature.imageUrl} crop />
                  <span className="absolute inset-0 grid place-items-center bg-black/25"><span className="grid h-8 w-8 place-items-center rounded-full bg-[var(--red)] text-[var(--accent-ink)] sm:h-12 sm:w-12"><svg viewBox="0 0 24 24" aria-hidden="true" fill="currentColor" className="h-4 w-4 sm:h-6 sm:w-6"><path d="M8 5v14l11-7z" /></svg></span></span>
                </div>
                <div className="mt-2 flex items-center gap-2"><span className="h-1 flex-1 rounded-full bg-[var(--line)]"><span className="block h-full w-1/3 rounded-full bg-[var(--red)]" /></span><span className="text-[10px] font-semibold sm:text-xs">MP4</span></div>
              </div>
            </div>
          ) : (
            <div className="feature-mini-card mx-auto h-full max-w-xs rounded-lg border p-2 shadow-md"><MangaSample imageUrl={feature.imageUrl} /></div>
          )}
        </div>
      </div>
    </div>
  );
}

export function WhyUseSection({ features = whyUseFeatures, onAction }: WhyUseSectionProps) {
  const headingId = useId();

  if (!features.length) return null;

  return (
    <section aria-labelledby={headingId} className="relative mx-auto max-w-6xl px-6 py-20 lg:py-24">
      <header className="text-center">
        <p className="text-xs font-semibold uppercase tracking-[0.2em] text-[var(--red)]">MORE THAN A FILTER</p>
        <h2 id={headingId} className="mt-3! text-3xl font-semibold! tracking-tight sm:text-4xl lg:text-5xl">Why Try Mangaka AI</h2>
        <p className="mx-auto! mt-4! max-w-xl text-base leading-relaxed text-[var(--muted)]">Four reasons it feels like an actual creative desk—from your very first sentence to a finished anime clip.</p>
      </header>
      <div className="mt-16 space-y-16 lg:space-y-24">
        {features.map((feature,index)=>(
          <article key={feature.id} className="grid grid-cols-1 items-center gap-8 lg:grid-cols-12 lg:gap-12">
            <div className={`min-w-0 lg:col-span-5 ${index%2 ? "lg:order-2" : ""}`}>
              <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--red)]">{feature.eyebrow}</p>
              <h3 className="mt-2! text-2xl font-semibold! leading-tight tracking-tight sm:text-3xl">{feature.title}</h3>
              <p className="mt-3! text-sm leading-relaxed text-[var(--muted)] sm:text-base">{feature.body}</p>
              <button type="button" disabled={!onAction} onClick={()=>onAction?.(feature.id)} className="feature-cta mt-6 inline-flex items-center gap-2 rounded-full border px-5 py-2.5 text-sm! font-medium! transition-colors">
                {feature.ctaLabel} <span aria-hidden="true">→</span>
              </button>
            </div>
            <div className={`min-w-0 lg:col-span-7 ${index%2 ? "lg:order-1" : ""}`}><FeatureVisual feature={feature} /></div>
          </article>
        ))}
      </div>
    </section>
  );
}
