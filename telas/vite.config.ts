import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig(({ command }) => {
  if (command === "build" && !process.env.VITE_WHATSAPP_NUMERO) {
    throw new Error("defina VITE_WHATSAPP_NUMERO, o número que recebe os pedidos");
  }
  return {
    plugins: [react()],
    // Sem data: no CSS, a política de segurança do Caddy aceita só arquivos do próprio site.
    build: { assetsInlineLimit: 0 },
    server: { proxy: { "/api": "http://localhost:8000" } },
  };
});
