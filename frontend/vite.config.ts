import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  // Enterprise modern browser target: safari14.1 avoids esbuild's safari14.0 destructuring limitation
  build: {
    target: ["es2020", "edge88", "firefox78", "chrome87", "safari14.1"],
  },
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    fs: {
      strict: true,
    },
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
    },
  },
});
