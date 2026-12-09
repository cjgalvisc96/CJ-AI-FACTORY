import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  server: { proxy: { "/api": process.env.FACTORY_API ?? "http://factory.cjf.localtest.me" } },
});
