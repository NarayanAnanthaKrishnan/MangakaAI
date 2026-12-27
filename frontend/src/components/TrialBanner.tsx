"use client";
import { useEffect, useRef, useState } from "react";
import { BYOK, mageKey, trialState } from "../lib/mageKey";
declare global {
    interface Window {
        turnstile?: {
            render: (element: HTMLElement, options: Record<string, unknown>) => string;
            remove: (id: string) => void;
        };
    }
}
export function TrialBanner() {
    const [state, setState] = useState(trialState()), [challenge, setChallenge] = useState<{
        resolve: (value: string) => void;
        reject: (error: Error) => void;
    } | null>(null), [connected, setConnected] = useState(false), [error, setError] = useState("");
    const container = useRef<HTMLDivElement>(null);
    useEffect(() => { const update = () => { setState(trialState()); setConnected(!!mageKey()); }; const show = (event: Event) => { setError(""); setChallenge((event as CustomEvent).detail); }; window.addEventListener("trial-updated", update); window.addEventListener("mage-key-changed", update); window.addEventListener("trial-challenge", show); update(); return () => { window.removeEventListener("trial-updated", update); window.removeEventListener("mage-key-changed", update); window.removeEventListener("trial-challenge", show); }; }, []);
    useEffect(() => { if (!challenge)
        return; let id: string | undefined; let disposed = false; const render = () => { if (disposed || !container.current || !window.turnstile)
        return; id = window.turnstile.render(container.current, { sitekey: state?.site_key, action: "sponsored-trial", callback: (token: string) => { challenge.resolve(token); setChallenge(null); }, "error-callback": () => setError("Verification is unavailable. Close and try again."), "expired-callback": () => setError("Verification expired. Close and try again.") }); }; let script: HTMLScriptElement | undefined; if (window.turnstile)
        render();
    else {
        script = document.createElement("script");
        script.src = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";
        script.async = true;
        script.onload = render;
        script.onerror = () => setError("Verification could not load. Close and try again.");
        document.head.append(script);
    } return () => { disposed = true; if (id)
        window.turnstile?.remove(id); }; }, [challenge, state?.site_key]);
    if (!BYOK || !state?.enabled)
        return null;
    return <><p role="status" className="muted">{connected ? "Using your Mage key. Unused free trials remain available." : `Free manga: ${state.states.manga}. Free animation: ${state.states.anime}. Trial includes one page and one 5-second video with audio; settings are fixed. Further changes require your Mage key.`}</p>{challenge && <div className="overlay"><section className="drawer" role="dialog" aria-modal="true" aria-label="Verify free trial"><h2>Verify your free trial</h2><div ref={container}/>{error && <p role="alert">{error}</p>}<button autoFocus onClick={() => { challenge.reject(new Error("Trial verification cancelled.")); setChallenge(null); }}>Close</button></section></div>}</>;
}
