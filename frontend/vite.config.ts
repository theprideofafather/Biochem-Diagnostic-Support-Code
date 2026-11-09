// Vite settings for the development server, the build and the tests.
/// <reference types="vitest/config" />
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv } from "vite";

// The API runs on 127.0.0.1:8000 (backend/README.md). In development Vite forwards /api to it,
// so the browser sees one origin and the API needs no CORS settings (D-059). `vite preview`, which
// serves the production build, uses the same proxy. API_TARGET points it at another API, e.g. the
// performance evaluation's on port 8001 (D-084).
export default defineConfig(({ mode }) => ({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    // The in-app user guide shows the Markdown in docs/user-guide, so the guides have one source
    // (D-099). Only that folder is opened to the dev server, beside the app's own files.
    fs: { allow: [".", "../docs/user-guide"] },
    proxy: { "/api": loadEnv(mode, ".", "API_").API_TARGET ?? "http://127.0.0.1:8000" },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    css: false,
    testTimeout: 20_000,
  },
}));
