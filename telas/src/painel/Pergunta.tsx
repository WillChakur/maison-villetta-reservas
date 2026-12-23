import { type ReactNode, useEffect, useRef, useState } from "react";
import { cedoDemais } from "./toques.ts";

type Props = {
  titulo: string;
  sim: string;
  children: ReactNode;
  aoResponder: (sim: boolean) => void;
};

/** Fechar com Esc ou com o botão de voltar do celular vale como não. */
export function Pergunta({ titulo, sim, children, aoResponder }: Props) {
  const janela = useRef<HTMLDialogElement>(null);
  const [abriuEm] = useState(() => performance.now());
  useEffect(() => {
    if (!janela.current?.open) janela.current?.showModal();
  }, []);

  return (
    <dialog
      className="pergunta"
      aria-labelledby="titulo-da-pergunta"
      ref={janela}
      onClose={(evento) => aoResponder(evento.currentTarget.returnValue === "sim")}
    >
      <h2 id="titulo-da-pergunta">{titulo}</h2>
      {children}
      <div className="acoes">
        <button type="button" className="botao botao-claro" onClick={() => janela.current?.close()}>
          Não, manter
        </button>
        <button
          type="button"
          className="botao"
          onClick={() => {
            if (!cedoDemais(abriuEm)) janela.current?.close("sim");
          }}
        >
          {sim}
        </button>
      </div>
    </dialog>
  );
}
