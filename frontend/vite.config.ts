import path from "node:path";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Dev server stays on loopback; the backend is reached through the /api proxy.
// The e2e suite runs its own pair on other loopback ports (PP_WEB_PORT, PP_API_URL).
const API = process.env.PP_API_URL ?? "http://127.0.0.1:8000";
const WEB_PORT = Number(process.env.PP_WEB_PORT ?? 5173);

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: { "@": path.resolve(import.meta.dirname, "./src") },
  },
  server: {
    host: "127.0.0.1",
    port: WEB_PORT,
    strictPort: true,
    proxy: {
      "/api": { target: API, changeOrigin: false, ws: true },
      "/mcp": { target: API, changeOrigin: false },
    },
  },
  preview: {
    host: "127.0.0.1",
    port: 4173,
    proxy: {
      "/api": { target: API, changeOrigin: false, ws: true },
      "/mcp": { target: API, changeOrigin: false },
    },
  },
  build: {
    rolldownOptions: {
      output: {
        // Long-lived vendor chunks: app deploys don't bust the framework cache.
        codeSplitting: {
          groups: [
            { name: "react", test: /node_modules[\\/](react|react-dom|scheduler|react-router)[\\/]/ },
            { name: "motion", test: /node_modules[\\/](motion|framer-motion|motion-dom|motion-utils)[\\/]/ },
            { name: "cmdk", test: /node_modules[\\/]cmdk[\\/]/ },
            { name: "sonner", test: /node_modules[\\/]sonner[\\/]/ },
            { name: "data", test: /node_modules[\\/](@tanstack|zustand)[\\/]/ },
          ],
        },
      },
    },
  },
});
