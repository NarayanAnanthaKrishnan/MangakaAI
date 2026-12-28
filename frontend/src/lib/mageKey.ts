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
    challenge_required: boolean;
    site_key: string;
    available: Record<string, boolean>;
    states: Record<string, string>;
};
let trial: TrialState | null = null;
export function trialState() { return trial; }
export async function refreshTrial() { if (!BYOK)
    return; try {
    const response = await fetch("/api/trial", { credentials: "same-origin", cache: "no-store" });
    if (response.ok) {
        trial = await response.json();
        window.dispatchEvent(new Event("trial-updated"));
    }
}
catch { } }
export function trialEligible(kind?: string) { if(kind&&kind!=="manga")return false; return !mageKey() && !!trial?.enabled && (kind ? !!trial.available[kind] : Object.values(trial.available).some(Boolean)); }
export async function trialToken(): Promise<string> { if (!trial?.challenge_required)
    return ""; return new Promise((resolve, reject) => window.dispatchEvent(new CustomEvent("trial-challenge", { detail: { resolve, reject } }))); }
export function needKey(kind?: string) { if (BYOK && !mageKey() && !trialEligible(kind)) {
    window.dispatchEvent(new Event("mage-key-required"));
    return true;
} return false; }
export function studioApiUrl(value: string) {
    const url = new URL(value, window.location.href);
    if (url.origin !== window.location.origin || !url.pathname.startsWith("/api/") || url.username || url.password)
        throw new Error("Invalid studio API URL.");
    return url.href;
}
