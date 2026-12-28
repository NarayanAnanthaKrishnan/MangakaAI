"use client";

import { useState } from "react";
import { api } from "../lib/studio";
import type { Job, Project } from "../lib/studio";

type Story = {
  project: Project;
  generations: Job[];
  cast: { name: string; description: string }[];
};

export function Showcase() {
  const [story, setStory] = useState<Story | null>(null);
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function explore() {
    setError("");
    if (story) { setOpen(true); return; }
    setLoading(true);
    try {
      const data = await api<{ stories: Story[] }>("/showcase");
      if (!data.stories[0]) throw new Error("Missing sample");
      setStory(data.stories[0]);
      setOpen(true);
    } catch {
      setError("The sample could not load. Try again.");
    } finally {
      setLoading(false);
    }
  }

  const manga = story?.generations.find(job => job.type === "manga");
  const anime = story?.generations.find(job => job.type === "anime");

  return (
    <section className="story-showcase" aria-labelledby="sample-story-title">
      <header className="story-showcase-header">
        <div>
          <span className="eyebrow">A STORY MADE HERE</span>
          <h2 id="sample-story-title">Midnight Train</h2>
          <p>A lantern-lit station. One last departure. Follow Sora and her clockwork fox, Kip, from manga to motion.</p>
        </div>
        <button type="button" className="outline" disabled={loading} aria-expanded={open} aria-controls="sample-story-content" onClick={() => open ? setOpen(false) : void explore()}>
          {loading ? "Loading sample…" : open ? "Close sample" : "Explore sample story"}
        </button>
      </header>
      {error && <p role="alert">{error}</p>}
      <div id="sample-story-content" hidden={!open}>
        {story && open && <div className="story-showcase-media">
          <figure>
            <figcaption><strong>The manga</strong><span>One page · Full color</span></figcaption>
            <a href={manga?.output_url || undefined} target="_blank" rel="noreferrer" aria-label="Open Midnight Train manga at full size">
              <img src={manga?.output_url || undefined} alt="Midnight Train: Sora and Kip race across a misty platform to catch the last steam train." width={1664} height={2496} loading="lazy" />
            </a>
            <p className="story-media-note">Select the page to read it at full size.</p>
          </figure>
          <div className="story-showcase-motion">
            <figure>
              <figcaption><strong>The anime</strong><span>12 seconds · 720p</span></figcaption>
              <video src={anime?.output_url || undefined} controls playsInline preload="metadata" aria-label="Midnight Train sample animation" />
            </figure>
            <div className="story-showcase-cast">
              <h3>Meet the cast</h3>
              {story.cast.map(member => <p key={member.name}><strong>{member.name}</strong><span>{member.description}</span></p>)}
            </div>
            <p className="story-media-note">An example story, ready to read and watch.</p>
          </div>
        </div>}
      </div>
    </section>
  );
}
