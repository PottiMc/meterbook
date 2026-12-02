import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const backend = process.env.METERBOOK_BACKEND ?? "http://127.0.0.1:8000";

export default defineConfig(({ command }) => ({
  plugins: [react()],
  // Relative asset URLs in production: the backend injects <base href="{prefix}/">, so the
  // same build works at "/" and behind Home Assistant ingress. The dev server stays at "/".
  base: command === "build" ? "./" : "/",
  server: {
    proxy: {
      "/api": backend,
    },
  },
  build: {
    outDir: "dist",
    chunkSizeWarningLimit: 1200,
  },
}));
