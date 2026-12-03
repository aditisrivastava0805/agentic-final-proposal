import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Dev: `npm run dev` serves on 5173 and forwards /api to Flask on 8000, so
// code changes reload instantly. Build: `npm run build` writes dist/, which
// Flask serves (decision 46).
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: { "/api": "http://127.0.0.1:8000" },
  },
  test: {
    include: ["src/**/*.test.js"],
  },
});
