import type { NextConfig } from "next";

const dev = process.env.NODE_ENV === "development";
// The built app calls the API on its own address ('self'), through the proxy. A development server calls port 8000.
// NEXT_PUBLIC_API_URL, when set at build time, replaces both.
const api = process.env.NEXT_PUBLIC_API_URL
  ?? (dev ? "http://localhost:8000 http://127.0.0.1:8000 http://[::1]:8000" : "");

// Next.js inlines its startup scripts, so scripts need 'unsafe-inline'. Development adds eval and the reload socket.
const policy = [
  "default-src 'self'",
  `script-src 'self' 'unsafe-inline'${dev ? " 'unsafe-eval'" : ""}`,
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob:",
  "font-src 'self' data:",
  `connect-src 'self' ${api}${dev ? " ws:" : ""}`,
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join("; ");

const nextConfig: NextConfig = {
  distDir: process.env.NEXT_DIST_DIR ?? ".next",
  // The container image sets NEXT_OUTPUT=standalone. Tests keep using next start.
  output: process.env.NEXT_OUTPUT === "standalone" ? "standalone" : undefined,
  // Keep Next.js from writing its own AGENTS.md into this folder.
  agentRules: false,
  experimental: { agentUpgrade: false },
  poweredByHeader: false,
  turbopack: {
    rules: { "*.css": { loaders: ["@tailwindcss/turbopack"], as: "*.css" } },
  },
  async headers() {
    return [{
      source: "/:path*",
      headers: [
        { key: "Content-Security-Policy", value: policy },
        { key: "X-Frame-Options", value: "DENY" },
        { key: "X-Content-Type-Options", value: "nosniff" },
        { key: "Referrer-Policy", value: "no-referrer" },
        { key: "Cross-Origin-Opener-Policy", value: "same-origin" },
        { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=(), payment=(), usb=()" },
      ],
    }];
  },
};

export default nextConfig;
