export const BYOK = process.env.NEXT_PUBLIC_REQUIRE_USER_API_KEY === "true";
const name = "mangaka-mage-key";
let key = "";
let version = 0;
export const credentialVersion = () => version;
export function mageKey() {
    if (!BYOK || typeof window === "undefined")
        return "";
    if (!key)
        try {
            key = sessionStorage.getItem(name) || localStorage.getItem(name) || "";
        }
        catch { }
    return key;
}
export function forgetKey() { version++; key = ""; try {
    sessionStorage.removeItem(name);
    localStorage.removeItem(name);
}
catch { } window.dispatchEvent(new Event("mage-key-changed")); }
export function connectKey(value: string, remember: boolean) { forgetKey(); key = value; try {
    (remember ? localStorage : sessionStorage).setItem(name, value);
}
catch { } window.dispatchEvent(new Event("mage-key-changed")); }
export function keyHeaders(): Record<string, string> { const value = mageKey(); return value ? { "X-Mage-Api-Key": value } : {}; }
export type TrialState = {
    enabled: boolean;
    configured: boolean;
    challenge_required: boolean;
    site_key: string;
    available: Record<string, boolean>;
    states: Record<string, string>;
};
let trial: TrialState | null = null;
export function trialState() { return trial; }
let trialLoad: "loading" | "ready" | "error" = "loading";
let trialRequest: Promise<void> | null = null;
export const trialLoadState = () => trialLoad;
export function trialMessage() {
    if (trialLoad === "loading") return "Checking free manga availability...";
    if (trialLoad === "error") return "Couldn't check free manga availability.";
    if (!trial?.enabled) return "This deployment requires a Mage key to create.";
    if (trial.states.manga === "running") return "Your free manga is already processing. Open My stories to view it.";
    if (trial.states.manga === "used") return "Your free manga has been used. Connect your Mage key to keep creating.";
    if (trial.available.manga) return "One free manga. No Mage key needed. Animation and further creation require your key.";
    return "Free manga is temporarily unavailable.";
}
export async function refreshTrial() {
    if (!BYOK) return;
    if (trialRequest) return trialRequest;
    trialLoad = "loading";
    window.dispatchEvent(new Event("trial-updated"));
    trialRequest = (async () => {
        try {
            const response = await fetch("/api/trial", { credentials: "same-origin", cache: "no-store" });
            if (!response.ok) throw new Error("Trial status unavailable");
            trial = await response.json();
            trialLoad = "ready";
        } catch { trialLoad = "error"; }
        finally { trialRequest = null; window.dispatchEvent(new Event("trial-updated")); }
    })();
    return trialRequest;
}
export function trialEligible(kind?: string) { if(kind&&kind!=="manga")return false; return trialLoad === "ready" && !mageKey() && !!trial?.enabled && (kind ? !!trial.available[kind] : Object.values(trial.available).some(Boolean)); }
export async function trialToken(): Promise<string> { if (!trial?.challenge_required)
    return ""; return new Promise((resolve, reject) => window.dispatchEvent(new CustomEvent("trial-challenge", { detail: { resolve, reject } }))); }
export function needKey(kind?: string) { if (BYOK && !mageKey() && trialLoad !== "ready") return true; if (BYOK && !mageKey() && !trialEligible(kind)) {
    window.dispatchEvent(new Event("mage-key-required"));
    return true;
} return false; }
export function studioApiUrl(value: string) {
    const url = new URL(value, window.location.href);
    if (url.origin !== window.location.origin || !url.pathname.startsWith("/api/") || url.username || url.password)
        throw new Error("Invalid studio API URL.");
    return url.href;
}
