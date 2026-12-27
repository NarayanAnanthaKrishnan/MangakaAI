"use client";
import { useEffect, useRef, useState } from "react";
import { BYOK, mageKey, connectKey, forgetKey, keyHeaders, credentialVersion } from "../lib/mageKey";
export function MageKeyManager() {
    const [open, setOpen] = useState(false), [connected, setConnected] = useState(false), [value, setValue] = useState(""), [remember, setRemember] = useState(false), [balance, setBalance] = useState<number | null>(null), [error, setError] = useState(""), [busy, setBusy] = useState(false);
    useEffect(() => { let last = 0; const refresh = () => { if (!BYOK || !mageKey() || Date.now() - last < 5000)
        return; last = Date.now(); const requestedKey = mageKey(); void fetch("/api/balance", { redirect: "error", headers: keyHeaders(), credentials: "same-origin", cache: "no-store" }).then(r => r.ok ? r.json() : null).then(data => { if (data && mageKey() === requestedKey)
        setBalance(data.remaining_gems); }).catch(() => { }); }; const visible = () => { if (!document.hidden)
        refresh(); }; refresh(); window.addEventListener("mage-balance-refresh", refresh); document.addEventListener("visibilitychange", visible); return () => { window.removeEventListener("mage-balance-refresh", refresh); document.removeEventListener("visibilitychange", visible); }; }, [connected]);
    const verification = useRef<AbortController | null>(null);
    const cancel = () => { verification.current?.abort(); setBusy(false); setValue(""); setOpen(false); };
    useEffect(() => () => verification.current?.abort(), []);
    const input = useRef<HTMLInputElement>(null);
    useEffect(() => { const show = () => setOpen(true), changed = () => { setConnected(!!mageKey()); setBalance(null); }; changed(); window.addEventListener("mage-key-required", show); window.addEventListener("mage-key-changed", changed); return () => { window.removeEventListener("mage-key-required", show); window.removeEventListener("mage-key-changed", changed); }; }, []);
    useEffect(() => { if (!open)
        return; const previous = document.activeElement as HTMLElement; input.current?.focus(); return () => previous?.focus(); }, [open]);
    async function verify() {
        verification.current?.abort();
        const controller = new AbortController();
        verification.current = controller;
        const version = credentialVersion();
        const submitted = value.trim();
        setBusy(true);
        setError("");
        try {
            const response = await fetch("/api/byok/verify", { method: "POST", redirect: "error", signal: controller.signal, credentials: "same-origin", headers: { "X-Mage-Api-Key": submitted } });
            const data = await response.json();
            if (controller.signal.aborted || version !== credentialVersion())
                return;
            if (!response.ok)
                throw new Error(typeof data.detail === "string" ? data.detail : "Check your Mage API key.");
            connectKey(submitted, remember);
            setBalance(data.remaining_gems);
            setConnected(true);
            setValue("");
            setOpen(false);
        }
        catch (e) {
            if (!controller.signal.aborted)
                setError(e instanceof Error ? e.message : "Could not verify key.");
        }
        finally {
            if (verification.current === controller)
                setBusy(false);
        }
    }
    if (!BYOK)
        return null;
    return <><button className="outline" onClick={() => setOpen(true)}>{connected ? balance === null ? "Mage connected" : "~" + balance.toLocaleString() + " Gems" : "Connect key"}</button>{connected && <button className="text-button" onClick={() => { verification.current?.abort(); forgetKey(); setValue(""); setBalance(null); }}>Disconnect / Forget key</button>}{open && <div className="overlay"><section className="drawer" role="dialog" aria-modal="true" aria-label="Connect Mage API Key" onKeyDown={e => { if (e.key === "Escape")
        cancel(); if (e.key === "Tab") {
        const nodes = Array.from(e.currentTarget.querySelectorAll<HTMLElement>('button:not(:disabled),input,a'));
        if (e.shiftKey && document.activeElement === nodes[0]) {
            e.preventDefault();
            nodes.at(-1)?.focus();
        }
        else if (!e.shiftKey && document.activeElement === nodes.at(-1)) {
            e.preventDefault();
            nodes[0]?.focus();
        }
    } }}><h2>Connect Mage API Key</h2><p><a href="https://www.mage.space/api?tab=api-keys" target="_blank" rel="noreferrer">Mage &rarr; API (Beta) &rarr; API Keys &rarr; Create API key</a>. Copy it once; use a dedicated key you can revoke anytime.</p><p>API access requires a Gem pack or membership (free web-app Gems don't apply to API calls). Your key stays in this browser and is sent over HTTPS only to proxy your Mage requests. We don't store or log it.</p><label>API key<input ref={input} type="password" autoComplete="off" value={value} placeholder="mage_sk_..." onChange={e => setValue(e.target.value)}/></label><label><input type="checkbox" checked={remember} onChange={e => setRemember(e.target.checked)}/>Remember key in this browser</label><p>Off: this tab only. Stories are tied to this browser's anonymous session.</p>{error && <p role="alert">{error}</p>}<button className="primary" disabled={busy || !value.trim()} onClick={() => void verify()}>Verify &amp; Connect</button><button onClick={cancel}>Close</button></section></div>}</>;
}
