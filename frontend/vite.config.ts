import path from "node:path";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig, type Plugin } from "vite";

// The UI font is discovered only after the CSS has loaded; preloading the two faces the first
// screen uses lets the headline paint in its own font without waiting for that round trip.
function preloadFonts(): Plugin {
  return {
    name: "pp-preload-fonts",
    apply: "build",
    transformIndexHtml(html, ctx) {
      const fonts = Object.keys(ctx.bundle ?? {}).filter((f) => /geist(-mono)?-latin-wght-normal-[\w-]+\.woff2$/.test(f));
      return {
        html,
        tags: fonts.map((f) => ({ tag: "link", attrs: { rel: "preload", as: "font", type: "font/woff2", crossorigin: "", href: `/${f}` }, injectTo: "head" as const })),
      };
    },
  };
}

// Dev server stays on loopback; the backend is reached through the /api proxy.
// The e2e suite runs its own pair on other loopback ports (PP_WEB_PORT, PP_API_URL).
const API = process.env.PP_API_URL ?? "http://127.0.0.1:8000";
const WEB_PORT = Number(process.env.PP_WEB_PORT ?? 5173);

export default defineConfig({
  plugins: [react(), tailwindcss(), preloadFonts()],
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
            { name: "sonner", test: /node_modules[\\/]sonner[\\/]/ },
            { name: "data", test: /node_modules[\\/](@tanstack|zustand)[\\/]/ },
          ],
        },
      },
    },
  },
});
