import { type ReactNode, StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { FaixaDaDemonstracao, SENHA_DA_DEMONSTRACAO } from "./demonstracao.tsx";
import "./estilo.css";

/** Um erro não tratado faz o React apagar a tela. Uma frase é melhor que uma página em branco. */
export function montar(tela: ReactNode): void {
  const raiz = document.getElementById("tela") as HTMLElement;
  createRoot(raiz, {
    onUncaughtError(erro) {
      console.error(erro);
      const aviso = document.createElement("p");
      aviso.className = "aviso";
      aviso.role = "alert";
      aviso.textContent = "Esta tela parou de funcionar. Recarregue a página para continuar.";
      raiz.replaceChildren(aviso);
    },
  }).render(
    <StrictMode>
      {SENHA_DA_DEMONSTRACAO && <FaixaDaDemonstracao />}
      {tela}
    </StrictMode>,
  );
}
