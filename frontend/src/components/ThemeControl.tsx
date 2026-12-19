"use client";

import { useEffect, useRef, useState } from "react";

type Theme = "system" | "light" | "dark";
const storageKey = "mangaka-theme";
const preference = "(prefers-color-scheme: dark)";
const choices: { value: Theme; label: string; icon: string }[] = [
  { value: "light", label: "Light", icon: "☼" },
  { value: "dark", label: "Dark", icon: "☾" },
  { value: "system", label: "System", icon: "◐" },
];

function readTheme(): Theme {
  try {
    const value = localStorage.getItem(storageKey);
    return value === "light" || value === "dark" ? value : "system";
  } catch {
    return "system";
  }
}

function applyTheme(theme: Theme) {
  const resolved = theme === "system" ? (matchMedia(preference).matches ? "dark" : "light") : theme;
  document.documentElement.dataset.theme = resolved;
}

export function ThemeControl() {
  const [theme, setTheme] = useState<Theme>("system");
  const menu = useRef<HTMLDetailsElement>(null);
  const trigger = useRef<HTMLElement>(null);
  const selected = useRef<Theme>("system");

  useEffect(() => {
    const sync = () => {
      selected.current = readTheme();
      setTheme(selected.current);
      applyTheme(selected.current);
    };
    sync();
    const media = matchMedia(preference);
    const systemChanged = () => applyTheme(selected.current);
    const storageChanged = (event: StorageEvent) => {
      if (!event.key || event.key === storageKey) sync();
    };
    const closeOutside = (event: PointerEvent) => {
      if (menu.current?.open && !menu.current.contains(event.target as Node)) menu.current.open = false;
    };
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape" && menu.current?.open) {
        menu.current.open = false;
        trigger.current?.focus();
      }
    };
    media.addEventListener("change", systemChanged);
    window.addEventListener("storage", storageChanged);
    document.addEventListener("pointerdown", closeOutside);
    document.addEventListener("keydown", closeOnEscape);
    return () => {
      media.removeEventListener("change", systemChanged);
      window.removeEventListener("storage", storageChanged);
      document.removeEventListener("pointerdown", closeOutside);
      document.removeEventListener("keydown", closeOnEscape);
    };
  }, []);

  function choose(value: Theme) {
    selected.current = value;
    setTheme(value);
    applyTheme(value);
    try { localStorage.setItem(storageKey, value); } catch { /* Theme remains usable without storage. */ }
    if (menu.current) menu.current.open = false;
    trigger.current?.focus();
  }

  return (
    <details className="theme-control" ref={menu}>
      <summary ref={trigger} aria-label="Appearance" title="Appearance">
        <span className="theme-icon theme-icon-light" aria-hidden="true">☼</span>
        <span className="theme-icon theme-icon-dark" aria-hidden="true">☾</span>
      </summary>
      <div className="theme-options" role="group" aria-label="Choose appearance">
        {choices.map(({ value, label, icon }) => (
          <button key={value} type="button" aria-pressed={theme === value} onClick={() => choose(value)}>
            <span aria-hidden="true">{icon}</span>{label}
            {theme === value && <span className="theme-check" aria-hidden="true">✓</span>}
          </button>
        ))}
      </div>
    </details>
  );
}
