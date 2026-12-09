import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  // The local ingress routes by host name, so the proxied request must carry the target's.
  server: { proxy: { "/api": { target: process.env.FACTORY_API ?? "http://factory.cjf.localtest.me", changeOrigin: true } } },
});
