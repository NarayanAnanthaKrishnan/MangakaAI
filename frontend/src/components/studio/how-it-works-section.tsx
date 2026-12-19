import { useId } from "react";

export interface HowItWorksSectionProps {
  onCtaClick?: () => void;
}

const steps = [
  {
    title: "Start with an idea or manga",
    description: "Describe your story in plain English, pick an optional style chip, or upload your own manga page directly—no prompt engineering required.",
  },
  {
    title: "Keep your cast consistent",
    description: "Optional. Save characters from your pages or upload portraits to your story's Cast so faces, outfits, and key details stay locked across scenes.",
  },
  {
    title: "Refine until it feels right",
    description: 'Edit your prompt, try another take, or ask for quick tweaks like "add rain" or "more dramatic." Every version is saved so you never lose earlier work.',
  },
  {
    title: "Bring it to life & download",
    description: "Turn your finished manga page into a cinematic anime video in one click. Preview them side by side and download both the manga image and MP4.",
  },
];

export function HowItWorksSection({ onCtaClick }: HowItWorksSectionProps) {
  const headingId = useId();

  return (
    <section aria-labelledby={headingId} className="relative mx-auto max-w-6xl px-6 py-20 lg:py-24">
      <div className="grid grid-cols-1 items-start gap-10 lg:grid-cols-12 lg:gap-12">
        <div className="relative isolate lg:sticky lg:top-24 lg:col-span-5">
          <div aria-hidden="true" className="how-it-works-glow pointer-events-none absolute -inset-12 -z-10" />
          <h2 id={headingId} className="font-[family-name:var(--font-display)] text-4xl font-semibold! leading-[1.1] tracking-tight lg:text-5xl">
            How Your Story Comes to Life
          </h2>
          <p className="mt-4! max-w-sm text-base leading-relaxed text-[var(--muted)]">
            Four simple steps take you from a plain-English idea—or your own manga page—to a finished anime video.
          </p>
          <button type="button" className="primary mt-8" onClick={onCtaClick ?? (() => document.getElementById("story-prompt")?.focus())}>
            Start Your Story <span aria-hidden="true">→</span>
          </button>
        </div>
        <ol role="list" className="flex flex-col gap-5 lg:col-span-7">
          {steps.map((step, index) => (
            <li key={step.title} className="how-it-works-card flex items-start gap-5 rounded-2xl border p-6 backdrop-blur-md transition duration-200 motion-safe:hover:-translate-y-0.5 sm:gap-6 sm:p-7">
              <span aria-hidden="true" className="shrink-0 pt-0.5 text-3xl leading-none font-semibold tabular-nums opacity-30">
                {String(index + 1).padStart(2, "0")}
              </span>
              <div className="min-w-0">
                <h3 className="mb-1.5! font-[family-name:var(--font-sans-ui)]! text-lg font-semibold!">{step.title}</h3>
                <p className="text-sm leading-relaxed text-[var(--muted)]">{step.description}</p>
              </div>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}
