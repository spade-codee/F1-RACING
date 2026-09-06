import { PHASE_DEVELOPMENT_SERVER } from "next/constants.js";

const API_ORIGIN = process.env.NEXT_PUBLIC_API_ORIGIN ?? "http://127.0.0.1:8000";

/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  // Traces the real module graph and emits a self-contained server bundle, so
  // the production image ships no node_modules tree and no build toolchain.
  output: "standalone",
  // Proxy the API through Next in development so the browser makes same-origin
  // requests. Avoids CORS entirely and means the client never needs to know
  // the backend's address.
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API_ORIGIN}/api/:path*` }];
  },
};

export default function config(phase) {
  return {
    ...nextConfig,
    // A production build must not replace a running dev server's chunks.
    // Keep production in .next for the existing Docker/standalone workflow.
    distDir: phase === PHASE_DEVELOPMENT_SERVER ? ".next-dev" : ".next",
  };
}
