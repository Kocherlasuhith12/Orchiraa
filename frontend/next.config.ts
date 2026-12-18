import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  distDir: process.env.NEXT_DIST_DIR ?? ".next",
  // The container image sets NEXT_OUTPUT=standalone. Tests keep using next start.
  output: process.env.NEXT_OUTPUT === "standalone" ? "standalone" : undefined,
  // Keep Next.js from writing its own AGENTS.md into this folder.
  agentRules: false,
  experimental: { agentUpgrade: false },
  turbopack: {
    rules: { "*.css": { loaders: ["@tailwindcss/turbopack"], as: "*.css" } },
  },
};

export default nextConfig;
