import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// The build goes into webapp/static, served by the Python server (python3 -m webapp serve).
// In development, `npm run dev` proxies the API to a server started on port 8000.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  build: { outDir: "../webapp/static", emptyOutDir: true, chunkSizeWarningLimit: 900 },
  server: { proxy: { "/api": "http://127.0.0.1:8000", "/status": "http://127.0.0.1:8000" } },
});
