import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv } from "vite";

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, ".", "");
  // In development the API runs on its own port; requests to /api and /media are passed to it.
  const apiTarget = env.API_PROXY_TARGET || "http://localhost:8000";
  return {
    plugins: [react()],
    server: {
      port: 5173,
      proxy: {
        // ws: the live-updates socket (/api/admin/live) goes through too
        "/api": { target: apiTarget, changeOrigin: false, ws: true },
        "/media": { target: apiTarget, changeOrigin: false },
      },
    },
    preview: {
      port: 4173,
      proxy: {
        "/api": { target: apiTarget, changeOrigin: false, ws: true },
        "/media": { target: apiTarget, changeOrigin: false },
      },
    },
    build: {
      sourcemap: false,
      chunkSizeWarningLimit: 700,
    },
  };
});
