import type { NextConfig } from "next";

const backendOrigin =
  process.env.BACKEND_ORIGIN ??
  (process.env.VERCEL ? undefined : "http://127.0.0.1:8000");

const config: NextConfig = {
  poweredByHeader: false,
  async rewrites() {
    return backendOrigin
      ? [{ source: "/api/:path*", destination: `${backendOrigin}/api/:path*` }]
      : [];
  },
};

export default config;
