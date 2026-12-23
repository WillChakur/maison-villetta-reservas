import { useRef, useState } from "react";
import { flushSync } from "react-dom";
import { Aviso } from "../Aviso.tsx";
import type { Chale } from "../api.ts";
import { janelaDe, useAgenda } from "../calendario/agenda.ts";
import { Calendario } from "../calendario/Calendario.tsx";
import { cabe, escolher, NADA, type Selecao, situacaoDoDia } from "../calendario/selecao.ts";
import { CHALES } from "../chales.ts";
import { contar, contarNoites, diaCurto } from "../datas.ts";
import { EscolhaDoChale } from "../EscolhaDoChale.tsx";
import { ForaDoAr } from "./ForaDoAr.tsx";
import type { PedidoGuardado } from "./pedidoGuardado.ts";
import { Resumo } from "./Resumo.tsx";

export function Escolha({ aoReservar }: { aoReservar: (pedido: PedidoGuardado) => void }) {
  const [chale, setChale] = useState<Chale>("maison");
  const [selecao, setSelecao] = useState<Selecao>(NADA);
  const [recusa, setRecusa] = useState("");
  const { agenda, recarregar } = useAgenda(chale);
  const cartao = useRef<HTMLElement>(null);
  const { nome } = CHALES[chale];
  const naoEstaLivre = `O ${nome} não está livre nessas datas. Escolha outras.`;

  const janela = agenda.estado === "pronta" ? janelaDe(agenda.ocupado) : null;
  // As datas ficam guardadas mesmo quando não cabem neste chalé, para valer de novo na volta.
  const livre = !janela || cabe(selecao, janela);
  const visivel = livre ? selecao : NADA;
  const aviso = livre ? recusa : naoEstaLivre;

  function mudar(nova: Selecao, motivo = "") {
    setSelecao(nova);
    setRecusa(motivo);
  }

  return (
    <>
      <h1 tabIndex={-1}>Reserve seu chalé</h1>
      <p className="abertura">
        Escolha as datas e veja o preço. O pedido guarda as noites por 30 minutos, enquanto você
        combina o sinal com a anfitriã.
      </p>
      <div className="colunas">
        <div>
          <EscolhaDoChale
            chale={chale}
            aoEscolher={(novo) => {
              setChale(novo);
              setRecusa("");
            }}
          />
          <section aria-labelledby="datas">
            <h2 id="datas">Datas</h2>
            {agenda.estado !== "fora" && (
              <div className="instrucao">
                {aviso && <Aviso key={aviso}>{aviso}</Aviso>}
                <p role="status">
                  {agenda.estado === "carregando"
                    ? `Carregando a agenda do ${nome}…`
                    : !aviso && instrucao(visivel)}
                </p>
              </div>
            )}
            {agenda.estado === "fora" && (
              <ForaDoAr chale={chale} selecao={selecao} aoTentar={recarregar} />
            )}
            {agenda.estado === "pronta" && !agenda.ligada && (
              <p className="aviso">
                A agenda do {nome} ainda não aparece aqui. Escolha as datas, e a anfitriã confere se
                estão livres.
              </p>
            )}
            {janela && (
              <>
                <Calendario
                  key={chale}
                  primeiro={janela.hoje}
                  ultimo={janela.fim}
                  selecao={visivel}
                  situacao={(dia) => situacaoDoDia(dia, visivel, janela)}
                  aoEscolher={(dia) => {
                    const nova = escolher(dia, visivel, janela);
                    flushSync(() => mudar(nova));
                    // No celular o preço fica abaixo do calendário, fora da tela.
                    if (nova.fase === "completa") {
                      cartao.current?.scrollIntoView({ block: "nearest" });
                    }
                  }}
                />
                <ul className="legenda">
                  <li data-situacao="livre">Livre</li>
                  <li data-situacao="ocupada">Ocupado</li>
                  <li data-situacao="so-saida">Ocupado à noite, serve para a saída</li>
                </ul>
                <p className="dica">Entrada a partir das 14h e saída até as 10h.</p>
              </>
            )}
          </section>
        </div>
        <section className="cartao" aria-labelledby="pedido" ref={cartao}>
          <h2 id="pedido">Preço e pedido</h2>
          <Resumo
            chale={chale}
            selecao={janela ? visivel : NADA}
            aoReservar={aoReservar}
            aoPerder={() => {
              mudar(NADA, naoEstaLivre);
              recarregar();
            }}
            aoRecusar={(entrada, motivo) => mudar({ fase: "entrada", entrada }, motivo)}
            // Uma seleção nova, mesmo com as datas de antes, refaz a cotação.
            aoTentar={() => mudar({ ...visivel })}
          />
        </section>
      </div>
    </>
  );
}

function instrucao(selecao: Selecao): string {
  if (selecao.fase === "vazia") return "Escolha o dia da entrada.";
  if (selecao.fase === "entrada") {
    return `Entrada: ${diaCurto(selecao.entrada)}. Agora escolha o dia da saída.`;
  }
  const noites = contar(contarNoites(selecao.entrada, selecao.saida), "noite", "noites");
  return `De ${diaCurto(selecao.entrada)}, a ${diaCurto(selecao.saida)}. São ${noites}.`;
}
