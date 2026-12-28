import { defineConfig } from "vite";
import tailwind from "@tailwindcss/vite";
const target = "http://" + (process.env.API_HOST || "127.0.0.1") + ":8000";
export default defineConfig({
  plugins: [tailwind()],
  server: {
    strictPort: true,
    proxy: {
      "/api": { target, changeOrigin: false },
      "/ws": { target, ws: true },
    },
  },
  test: { include: ["src/**/*.test.ts"] },
});
