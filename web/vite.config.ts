import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The production build is emitted straight into the FastAPI static folder,
// so one process serves both the API and the PWA.
export default defineConfig({
  plugins: [react()],
  build: {
    outDir: "../api/app/static",
    emptyOutDir: true,
  },
  server: {
    host: "127.0.0.1",
    port: 5173,
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
        ws: true,
      },
    },
  },
});
