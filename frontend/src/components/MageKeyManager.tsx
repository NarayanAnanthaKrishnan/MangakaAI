"use client";
import { useEffect, useRef, useState } from "react";
import { BYOK, mageKey, connectKey, forgetKey, keyHeaders, credentialVersion, trialEligible, trialMessage } from "../lib/mageKey";
export function MageKeyManager({projectId,onUseFree}:{projectId:string|null;onUseFree:()=>void}) {
    const [,refreshTrialView]=useState(0);
    useEffect(()=>{const update=()=>refreshTrialView(n=>n+1);window.addEventListener("trial-updated",update);return()=>window.removeEventListener("trial-updated",update);},[]);
    const continuation=useRef<(()=>void)|null>(null);
    const [animation,setAnimation]=useState(false);
    const [open, setOpen] = useState(false), [connected, setConnected] = useState(false), [value, setValue] = useState(""), [remember, setRemember] = useState(false), [balance, setBalance] = useState<number | null>(null), [error, setError] = useState(""), [busy, setBusy] = useState(false);
    const [balanceChecked,setBalanceChecked]=useState<number|null>(null);
    useEffect(()=>{
        let disposed=false,last=0,sequence=0,timer:ReturnType<typeof setTimeout>|undefined;
        const refresh=()=>{
            if(!BYOK||!mageKey())return;
            clearTimeout(timer);
            const delay=Math.max(0,5000-(Date.now()-last));
            if(delay){timer=setTimeout(refresh,delay);return;}
            last=Date.now();const requestedKey=mageKey(),version=credentialVersion(),request=++sequence;
            void fetch("/api/balance",{redirect:"error",headers:keyHeaders(),credentials:"same-origin",cache:"no-store"}).then(r=>r.ok?r.json():null).then(data=>{
                if(!disposed&&request===sequence&&data&&version===credentialVersion()&&mageKey()===requestedKey){setBalance(data.remaining_gems);setBalanceChecked(Date.now());}
            }).catch(()=>{});
        };
        const visible=()=>{if(!document.hidden)refresh();};refresh();window.addEventListener("mage-balance-refresh",refresh);document.addEventListener("visibilitychange",visible);
        return()=>{disposed=true;clearTimeout(timer);window.removeEventListener("mage-balance-refresh",refresh);document.removeEventListener("visibilitychange",visible);};
    },[connected]);
    const [visible, setVisible] = useState(false);
    const verification = useRef<AbortController | null>(null);
    const cancel = () => { verification.current?.abort(); continuation.current=null; setAnimation(false); setBusy(false); setValue(""); setOpen(false); };
    useEffect(() => { cancel(); }, [projectId]);
    useEffect(() => () => { verification.current?.abort(); continuation.current=null; }, []);
    const input = useRef<HTMLInputElement>(null);
    useEffect(() => { const show = (event:Event) => {
        verification.current?.abort();
        continuation.current=(event as CustomEvent<{animate?:()=>void}>).detail?.animate??null;
        setAnimation(!!continuation.current);setBusy(false);setError("");setVisible(false);setValue("");setOpen(true);
    }, changed = () => { setConnected(!!mageKey()); setBalance(null); }; changed(); window.addEventListener("mage-key-required", show); window.addEventListener("mage-key-changed", changed); return () => { window.removeEventListener("mage-key-required", show); window.removeEventListener("mage-key-changed", changed); }; }, []);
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
            setBalance(data.remaining_gems);setBalanceChecked(Date.now());
            setConnected(true);
            setValue("");
            setOpen(false);
            const resume=continuation.current;continuation.current=null;setAnimation(false);
            resume?.();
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
    return <><button title={connected?"Mage account-wide balance; last checked "+(balanceChecked?new Date(balanceChecked).toLocaleTimeString():"not yet"):undefined} className="outline" onClick={() => {continuation.current=null; setAnimation(false); setError(""); setVisible(false); setOpen(true);}}>{connected ? balance === null ? "Mage connected" : "~" + balance.toLocaleString() + " Gems" : "Connect key"}</button>{connected&&<small className="account-balance-caption">Account-wide</small>}{open && <div className={"overlay"+(animation?" animation-key-overlay":"")} onClick={cancel}><section className={"drawer key-drawer"+(animation?" animation-key-drawer":"")} role="dialog" aria-modal="true" aria-label={animation?"Connect your Mage key to animate":"Connect Mage API Key"} onClick={e=>e.stopPropagation()}>
      <div className="drawer-head"><div><span className="eyebrow">YOUR CREATIVE DESK</span><h2>{animation?"Connect your Mage key to animate":"Connect Mage API Key"}</h2></div><button className="close" aria-label="Close key settings" onClick={cancel}>&#215;</button></div>
      <p className="muted">{animation?"Your manga is ready. Add your Mage API key to bring this page to life.":"Use your own Gems to keep creating, refining, and animating."}</p>
      {!animation&&!connected&&<div className="settings-note"><p role="status">{trialMessage()}</p>{trialEligible("manga")&&<button type="button" className="outline" onClick={()=>{cancel();onUseFree();}}>Use my free manga instead</button>}</div>}
      {connected && <div className="settings-note"><strong>Mage connected</strong><p>Your key is ready for new creations.</p><button className="outline" onClick={()=>{if(!window.confirm("Disconnect your Mage key from this browser? Saved stories remain available."))return;verification.current?.abort();setBusy(false);forgetKey();setValue("");setBalance(null);}}>Disconnect / Forget key</button></div>}
      <div className="settings-note"><strong>Get your API key</strong><p>In Mage, open API (Beta) / API Keys and create a dedicated key you can revoke anytime.</p><a href="https://www.mage.space/api?tab=api-keys" target="_blank" rel="noreferrer">Open Mage API keys</a><p>API access requires a Gem pack or membership. Free web-app Gems do not apply.</p></div>
      <form className="key-form" onSubmit={e=>{e.preventDefault();if(!busy&&value.trim())void verify();}}>
        <label htmlFor="mage-api-key">API key</label><div className="key-input"><input id="mage-api-key" ref={input} type={visible?"text":"password"} autoComplete="off" spellCheck={false} value={value} placeholder="mage_sk_..." aria-describedby="key-privacy" onChange={e=>setValue(e.target.value)}/><button type="button" className="text-button" aria-pressed={visible} onClick={()=>setVisible(!visible)}>{visible?"Hide":"Show"}</button></div>
        <label className="remember-option"><input type="checkbox" checked={remember} onChange={e=>setRemember(e.target.checked)}/><span>Remember key in this browser<small>{remember?"Stays connected after you close this browser.":"Off: kept in this tab only."}</small></span></label>
        <p id="key-privacy" className="muted">Your key stays in this browser and is sent over HTTPS to proxy your Mage requests. We do not store or log it on the server.</p>
        {animation&&<p className="muted">Animation uses Gems from your Mage account and starts after your key is verified.</p>}
        {error&&<p className="inline-error" role="alert">{error}</p>}
        <div className="drawer-actions"><button className="primary full" disabled={busy||!value.trim()}>{busy?"Verifying...":animation?"Connect & animate":"Verify & Connect"}</button><button type="button" className="outline full" onClick={cancel}>Close</button></div>
      </form><p className="session-note">Stories belong to this browser's anonymous session, independently of your Mage key.</p>
    </section></div>}</>;
}
