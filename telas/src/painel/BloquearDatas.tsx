import { useRef, useState } from "react";
import { flushSync } from "react-dom";
import { Aviso } from "../Aviso.tsx";
import type { Chale } from "../api.ts";
import { type Agenda, janelaDe } from "../calendario/agenda.ts";
import { Calendario } from "../calendario/Calendario.tsx";
import {
  cabe,
  escolher,
  NADA,
  type Selecao,
  type Situacao,
  situacaoDoDia,
} from "../calendario/selecao.ts";
import { CHALES, TODOS_OS_CHALES } from "../chales.ts";
import { contar, contarNoites, type Dia, diaCurto, somarDias } from "../datas.ts";
import type { PedidoDaAnfitria } from "./api.ts";

type Props = {
  chale: Chale;
  aoTrocar: (chale: Chale) => void;
  agenda: Agenda;
  bloqueios: PedidoDaAnfitria[];
  agindo: string;
  aoBloquear: (entrada: Dia, saida: Dia) => void;
  aoLiberar: (bloqueio: PedidoDaAnfitria) => void;
};

/** O alvo de uma ação que ainda não tem código. */
export const BLOQUEIO_NOVO = "bloqueio novo";

export function BloquearDatas(props: Props) {
  const { chale, aoTrocar, agenda, bloqueios, agindo, aoBloquear, aoLiberar } = props;
  const [selecao, setSelecao] = useState<Selecao>(NADA);
  const botao = useRef<HTMLButtonElement>(null);
  const { nome } = CHALES[chale];

  const janela = agenda.estado === "pronta" ? janelaDe(agenda.ocupado) : null;
  // Depois de bloquear, as datas aparecem ocupadas e a escolha deixa de caber sozinha.
  const visivel = janela && cabe(selecao, janela) ? selecao : NADA;

  const bloqueioDo = (dia: Dia) =>
    bloqueios.find((b) => b.chale === chale && b.entrada <= dia && dia < b.saida);

  return (
    <div className="bloquear">
      <fieldset className="opcoes">
        <legend>Bloquear datas do chalé</legend>
        {TODOS_OS_CHALES.map((opcao) => (
          <label key={opcao} className="opcao">
            <input
              type="radio"
              name="chale"
              checked={opcao === chale}
              onChange={() => aoTrocar(opcao)}
            />
            {CHALES[opcao].nome}
          </label>
        ))}
      </fieldset>
      {agenda.estado === "carregando" && <p role="status">Carregando a agenda do {nome}…</p>}
      {agenda.estado === "fora" && <Aviso>A agenda do {nome} não respondeu.</Aviso>}
      {janela && (
        <>
          <p className="instrucao" role="status">
            {instrucao(visivel)}
          </p>
          <Calendario
            key={chale}
            primeiro={janela.hoje}
            ultimo={janela.fim}
            selecao={visivel}
            situacao={(dia): Situacao => {
              const naAgenda = situacaoDoDia(dia, visivel, janela);
              return naAgenda === "ocupada" && bloqueioDo(dia) ? "bloqueada" : naAgenda;
            }}
            aoEscolher={(dia) => {
              const nova = escolher(dia, visivel, janela);
              const bloqueio = bloqueioDo(dia);
              if (nova === visivel && bloqueio) return aoLiberar(bloqueio);
              flushSync(() => setSelecao(nova));
              botao.current?.scrollIntoView({ block: "nearest" });
            }}
          />
          <ul className="legenda">
            <li data-situacao="livre">Livre</li>
            <li data-situacao="ocupada">Com hóspede ou pedido</li>
            <li data-situacao="bloqueada">Bloqueado, toque para liberar</li>
          </ul>
          {visivel.fase === "completa" && (
            <button
              type="button"
              className="botao"
              ref={botao}
              aria-disabled={agindo !== ""}
              onClick={() => aoBloquear(visivel.entrada, visivel.saida)}
            >
              {agindo === BLOQUEIO_NOVO
                ? "Aguarde…"
                : `Bloquear ${noites(visivel.entrada, visivel.saida)} no ${nome}`}
            </button>
          )}
        </>
      )}
    </div>
  );
}

const noites = (entrada: Dia, saida: Dia) =>
  contar(contarNoites(entrada, saida), "noite", "noites");

function instrucao(selecao: Selecao): string {
  if (selecao.fase === "vazia") return "Toque na primeira noite que vai ficar fechada.";
  if (selecao.fase === "entrada") {
    return `Fecha ${diaCurto(selecao.entrada)}. Agora toque no dia em que o chalé reabre.`;
  }
  const { saida } = selecao;
  return `A última noite fechada é ${diaCurto(somarDias(saida, -1))}. O chalé reabre ${diaCurto(saida)}.`;
}
