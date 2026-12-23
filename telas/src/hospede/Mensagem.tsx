import { SENHA_DA_DEMONSTRACAO } from "../demonstracao.tsx";
import { mensagemDoLink } from "./whatsapp.ts";

/** Mostra o que vai ser enviado antes de sair da página. */
export function Mensagem({ link }: { link: string }) {
  return (
    <div className="mensagem">
      <blockquote>{mensagemDoLink(link)}</blockquote>
      {SENHA_DA_DEMONSTRACAO ? (
        <p className="dica">Esta é a prévia da mensagem. A demonstração não abre o WhatsApp.</p>
      ) : (
        <a className="botao" href={link} target="_blank" rel="noopener">
          Enviar pelo WhatsApp <span className="so-leitor">(abre em outra aba)</span>
        </a>
      )}
    </div>
  );
}
