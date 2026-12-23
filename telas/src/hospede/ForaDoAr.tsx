import { useEffect, useRef } from "react";
import { Aviso } from "../Aviso.tsx";
import type { Chale } from "../api.ts";
import type { Selecao } from "../calendario/selecao.ts";
import { Mensagem } from "./Mensagem.tsx";
import { linkDaPergunta } from "./whatsapp.ts";

type Props = { chale: Chale; selecao: Selecao; aoTentar: () => void };

export function ForaDoAr({ chale, selecao, aoTentar }: Props) {
  const bloco = useRef<HTMLDivElement>(null);
  useEffect(() => {
    bloco.current?.scrollIntoView({ block: "nearest" });
  }, []);

  return (
    <div className="fora-do-ar" ref={bloco}>
      <Aviso>
        O sistema de reservas não respondeu. Tente de novo ou combine as datas direto com a
        anfitriã.
      </Aviso>
      <button type="button" className="botao botao-claro" onClick={aoTentar}>
        Tentar de novo
      </button>
      <Mensagem link={linkDaPergunta(chale, selecao)} />
    </div>
  );
}
