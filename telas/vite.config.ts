import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig(({ command }) => {
  if (command === "build" && !process.env.VITE_WHATSAPP_NUMERO) {
    throw new Error("defina VITE_WHATSAPP_NUMERO, o número que recebe os pedidos");
  }
  return {
    plugins: [react()],
    build: {
      // Duas páginas, para o hóspede não baixar o painel.
      rolldownOptions: { input: { hospede: "index.html", painel: "painel/index.html" } },
      // Sem data: no CSS, a política de segurança do Caddy aceita só arquivos do próprio site.
      assetsInlineLimit: 0,
    },
    server: { proxy: { "/api": "http://localhost:8000" } },
  };
});
