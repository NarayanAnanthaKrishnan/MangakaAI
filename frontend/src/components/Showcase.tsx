"use client";
import { useState, useRef } from "react";
import { api, post } from "../lib/studio";
import type { Job, Project } from "../lib/studio";
import { ExportPdfModal } from "./ExportPdfModal";
import { needKey, mageKey, trialToken, refreshTrial } from "../lib/mageKey";
type Story = {
    project: Project;
    generations: Job[];
    cast: {
        name: string;
        description: string;
    }[];
};
export function Showcase({ onClone }: {
    onClone: (id: string, refine?: boolean) => void;
}) {
    const pending = useRef<string | null>(null);
    const [busy, setBusy] = useState(false);
    const [story, setStory] = useState<Story | null>(null), [pdf, setPdf] = useState(false), [error, setError] = useState("");
    async function clone(refine = false) {
        if (busy || !story)
            return;
        if (refine && !mageKey()) {
            window.dispatchEvent(new Event("mage-key-required"));
            return;
        }
        if (needKey(refine ? "manga" : "anime"))
            return;
        setBusy(true);
        setError("");
        try {
            if (!mageKey()) {
                await post("/trial/claim", { trial_token: await trialToken() });
                await refreshTrial();
            }
            pending.current ??= crypto.randomUUID();
            const project = await post<Project>("/showcase/" + story.project.id + "/clone", { idempotency_key: pending.current });
            pending.current = null;
            onClone(project.id,refine);
        }
        catch (e) {
            setError(e instanceof Error ? e.message : "Could not copy the sample. Try again.");
        }
        finally {
            setBusy(false);
        }
    }
    return <section className="hero"><button className="outline" onClick={() => void api<{
        stories: Story[];
    }>("/showcase").then(data => setStory(data.stories[0])).catch(() => setError("The sample could not load. Try again."))}>Explore sample story</button>{error && <p role="alert">{error}</p>}{story && <><h2>{story.project.title}</h2><p>Read-only benchmark story - Page 1 / 1 - Version 1 / 1</p><div className="studio-grid"><img style={{ maxWidth: "100%" }} src={story.generations[0].output_url!} alt="Sample manga page"/><video style={{ maxWidth: "100%" }} src={story.generations[1].output_url!} controls playsInline preload="metadata" aria-label="Sample anime preview"/></div><h3>Cast</h3>{story.cast.map(member => <p key={member.name}><strong>{member.name}</strong> - {member.description}</p>)}<button className="outline" onClick={() => setPdf(true)}>Finish Manga (PDF)</button><button className="outline" disabled={busy} onClick={() => void clone()}>Bring to life</button><button className="outline" disabled={busy} onClick={() => void clone(true)}>Change this page</button><button className="text-button" onClick={() => { setStory(null); setPdf(false); }}>Close sample</button>{pdf && <ExportPdfModal project={story.project} jobs={story.generations} onClose={() => setPdf(false)}/>}</>}</section>;
}
