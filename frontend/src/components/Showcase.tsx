"use client";
import { useState } from "react";
import { api } from "../lib/studio";
import type { Job, Project } from "../lib/studio";
type Story = {
    project: Project;
    generations: Job[];
    cast: {
        name: string;
        description: string;
    }[];
};
export function Showcase() {
    const [story, setStory] = useState<Story | null>(null), [error, setError] = useState("");
    return <section className="hero"><button className="outline" onClick={() => void api<{
        stories: Story[];
    }>("/showcase").then(data => setStory(data.stories[0])).catch(() => setError("The sample could not load. Try again."))}>Explore sample story</button>{error && <p role="alert">{error}</p>}{story && <><h2>{story.project.title}</h2><p>Read-only benchmark story - Page 1 / 1 - Version 1 / 1</p><div className="studio-grid"><img style={{ maxWidth: "100%" }} src={story.generations[0].output_url!} alt="Sample manga page"/><video style={{ maxWidth: "100%" }} src={story.generations[1].output_url!} controls playsInline preload="metadata" aria-label="Sample anime preview"/></div><h3>Cast</h3>{story.cast.map(member => <p key={member.name}><strong>{member.name}</strong> - {member.description}</p>)}<button className="text-button" onClick={() => setStory(null)}>Close sample</button></>}</section>;
}
