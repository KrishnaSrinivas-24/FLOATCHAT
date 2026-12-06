import { defineConfig } from "vite";
import react from "@vitejs/plugin-react-swc";

// In dev, /api is proxied to the FastAPI server (uvicorn api_server:app --port 8000).
export default defineConfig({
  server: {
    port: 5173,
    proxy: { "/api": { target: "http://127.0.0.1:8000", changeOrigin: true } },
  },
  plugins: [react()],
});
