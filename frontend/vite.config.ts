import path from "node:path";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Dev server stays on loopback; the backend is reached through the /api proxy.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: { "@": path.resolve(import.meta.dirname, "./src") },
  },
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    proxy: {
      "/api": { target: "http://127.0.0.1:8000", changeOrigin: false, ws: true },
    },
  },
  preview: { host: "127.0.0.1", port: 4173 },
  build: {
    rolldownOptions: {
      output: {
        // Long-lived vendor chunks: app deploys don't bust the framework cache.
        codeSplitting: {
          groups: [
            { name: "react", test: /node_modules[\\/](react|react-dom|scheduler|react-router)[\\/]/ },
            { name: "ui", test: /node_modules[\\/](radix-ui|@radix-ui|cmdk|sonner|motion|framer-motion|motion-dom|motion-utils)[\\/]/ },
            { name: "data", test: /node_modules[\\/](@tanstack|zustand)[\\/]/ },
          ],
        },
      },
    },
  },
});
