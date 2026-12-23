import { mensagemDoLink } from "./whatsapp.ts";

/** Mostra o que vai ser enviado antes de sair da página. */
export function Mensagem({ link }: { link: string }) {
  return (
    <div className="mensagem">
      <blockquote>{mensagemDoLink(link)}</blockquote>
      <a className="botao" href={link} target="_blank" rel="noopener">
        Enviar pelo WhatsApp <span className="so-leitor">(abre em outra aba)</span>
      </a>
    </div>
  );
}
