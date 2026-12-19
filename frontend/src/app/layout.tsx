import type { Metadata } from "next";
import type { ReactNode } from "react";
import localFont from "next/font/local";
import "./theme.css";
import "./globals.css";
import "./cinematic.css";

const geist = localFont({
  src: "./fonts/geist-latin.woff2",
  variable: "--font-geist",
  display: "swap",
  weight: "100 900",
});

// Resolve the stored or system preference before first paint, independently of hydration.
const themeBootstrap = `(()=>{let t="system";try{t=localStorage.getItem("mangaka-theme")||"system"}catch{}document.documentElement.dataset.theme=t==="light"||t==="dark"?t:matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light"})()`;

export const metadata: Metadata = {
  title: "Mangaka AI",
  description: "A studio for turning your story into manga and anime.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" className={geist.variable} suppressHydrationWarning>
      <head><script dangerouslySetInnerHTML={{ __html: themeBootstrap }} /></head>
      <body>{children}</body>
    </html>
  );
}
