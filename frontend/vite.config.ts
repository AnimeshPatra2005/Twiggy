import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: { port: 5173, host: true }, // host: true = listen on IPv4 and IPv6 (some browsers resolve localhost to 127.0.0.1)
});
