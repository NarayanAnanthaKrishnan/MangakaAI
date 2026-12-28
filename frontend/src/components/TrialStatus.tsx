"use client";
import {useEffect,useState} from "react";
import {BYOK,mageKey,refreshTrial,trialEligible,trialLoadState,trialMessage,trialState} from "../lib/mageKey";
export function TrialStatus() {
    const [,update]=useState(0);
    useEffect(()=>{const changed=()=>update(n=>n+1);window.addEventListener("trial-updated",changed);window.addEventListener("mage-key-changed",changed);return()=>{window.removeEventListener("trial-updated",changed);window.removeEventListener("mage-key-changed",changed);};},[]);
    if(!BYOK||mageKey())return null;
    const loading=trialLoadState()==="loading";
    const retry=trialLoadState()==="error"||(trialState()?.enabled&&!trialEligible("manga")&&trialState()?.states.manga==="unavailable");
    return <div className="trial-status"><p className="muted" role="status">{trialMessage()}</p>{trialEligible("manga")&&<small>Unused sponsored allowance is separate from paid creations.</small>}{retry&&<button type="button" className="text-button" disabled={loading} onClick={()=>void refreshTrial()}>Retry free manga availability</button>}{!trialEligible("manga")&&<button type="button" className="text-button" onClick={()=>window.dispatchEvent(new Event("mage-key-required"))}>Connect key to continue</button>}</div>;
}
