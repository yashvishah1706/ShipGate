import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Built into ../static so the FastAPI app serves the console from the same
// origin as the API: no CORS, one deployable.
export default defineConfig({
  plugins: [react()],
  base: "/static/",
  build: { outDir: "../static", emptyOutDir: true },
  server: { proxy: { "/api": "http://localhost:8000" } },
});
