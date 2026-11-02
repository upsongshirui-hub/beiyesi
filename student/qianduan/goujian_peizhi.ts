import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { fileURLToPath, URL } from "node:url";
import { defineConfig, type Plugin } from "vite";

const rukou: Plugin = {
  name: "pinyin-rukou",
  configureServer(server) {
    server.middlewares.use((req, _res, next) => {
      if (
        req.headers.accept?.includes("text/html") &&
        !req.url?.startsWith("/api") &&
        !req.url?.split("?")[0].includes(".")
      )
        req.url = "/student/rukou.html";
      next();
    });
  },
  configurePreviewServer(server) {
    server.middlewares.use((req, _res, next) => {
      if (
        req.headers.accept?.includes("text/html") &&
        !req.url?.startsWith("/api") &&
        !req.url?.split("?")[0].includes(".")
      )
        req.url = "/student/rukou.html";
      next();
    });
  },
};
export default defineConfig({
  base: "/student/",
  plugins: [rukou, react(), tailwindcss()],
  resolve: {
    alias: { "@": fileURLToPath(new URL("./yuanma", import.meta.url)) },
  },
  server: {
    port: 5173,
    strictPort: true,
    proxy: {
      "/api": {
        target: process.env.JINKE_API_TARGET || "http://127.0.0.1:8000",
        changeOrigin: false,
      },
    },
  },
  preview: {
    port: 5173,
    strictPort: true,
    proxy: {
      "/api": {
        target: process.env.JINKE_API_TARGET || "http://127.0.0.1:8000",
        changeOrigin: false,
      },
    },
  },
  build: {
    outDir: process.env.JINKE_BUILD_DIR || "dist",
    // Open classrooms may still lazy-load files from the previous build.
    // The platform launcher additionally publishes from a staging directory.
    emptyOutDir: false,
    rollupOptions: {
      input: fileURLToPath(new URL("./rukou.html", import.meta.url)),
    },
  },
});
