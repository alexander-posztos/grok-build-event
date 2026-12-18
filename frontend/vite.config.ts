import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// BACKEND_PORT lets a second checkout (a parallel worktree) run its own backend next to the main one.
const backend = `127.0.0.1:${process.env.BACKEND_PORT ?? 8000}`;

export default defineConfig({
  plugins: [react()],
  define: {
    "process.env.IS_PREACT": JSON.stringify("false"),
  },
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: `http://${backend}`,
        changeOrigin: true,
      },
      "/ws": {
        target: `ws://${backend}`,
        ws: true,
      },
    },
  },
});
