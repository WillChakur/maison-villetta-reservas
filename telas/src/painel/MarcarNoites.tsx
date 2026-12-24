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
  /** Responde se as noites ficaram marcadas. */
  aoMarcar: (marca: Marca, entrada: Dia, saida: Dia) => Promise<boolean>;
  aoLiberar: (bloqueio: PedidoDaAnfitria) => void;
};

/** O que as noites escolhidas viram. É também o alvo da ação, que ainda não tem código. */
export type Marca = "reserva" | "bloqueio";

export function MarcarNoites(props: Props) {
  const { chale, aoTrocar, agenda, bloqueios, agindo, aoMarcar, aoLiberar } = props;
  const [selecao, setSelecao] = useState<Selecao>(NADA);
  const botoes = useRef<HTMLDivElement>(null);
  const { nome } = CHALES[chale];

  const janela = agenda.estado === "pronta" ? janelaDe(agenda.ocupado) : null;
  const visivel = janela && cabe(selecao, janela) ? selecao : NADA;

  async function marcar(marca: Marca, entrada: Dia, saida: Dia) {
    // Uma escolha já marcada voltaria pronta no próximo chalé livre nessas datas. Quem começou outra
    // enquanto a API respondia fica com a nova.
    if (await aoMarcar(marca, entrada, saida)) {
      setSelecao((atual) => (atual === selecao ? NADA : atual));
    }
  }

  const bloqueioDo = (dia: Dia) =>
    bloqueios.find((b) => b.chale === chale && b.entrada <= dia && dia < b.saida);

  return (
    <div className="marcar">
      <fieldset className="opcoes">
        <legend>Chalé</legend>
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
              botoes.current?.scrollIntoView({ block: "nearest" });
            }}
          />
          <ul className="legenda">
            <li data-situacao="livre">Livre</li>
            <li data-situacao="ocupada">Com hóspede ou pedido</li>
            <li data-situacao="bloqueada">Bloqueado, toque para liberar</li>
          </ul>
          {visivel.fase === "completa" && (
            <div ref={botoes}>
              <button
                type="button"
                className="botao"
                aria-disabled={agindo !== ""}
                onClick={() => marcar("reserva", visivel.entrada, visivel.saida)}
              >
                {agindo === "reserva"
                  ? "Aguarde…"
                  : `Anotar reserva de ${noites(visivel.entrada, visivel.saida)} no ${nome}`}
              </button>
              <button
                type="button"
                className="botao botao-claro"
                aria-disabled={agindo !== ""}
                onClick={() => marcar("bloqueio", visivel.entrada, visivel.saida)}
              >
                {agindo === "bloqueio"
                  ? "Aguarde…"
                  : `Bloquear ${noites(visivel.entrada, visivel.saida)} no ${nome}`}
              </button>
            </div>
          )}
        </>
      )}
    </div>
  );
}

const noites = (entrada: Dia, saida: Dia) =>
  contar(contarNoites(entrada, saida), "noite", "noites");

function instrucao(selecao: Selecao): string {
  if (selecao.fase === "vazia") return "Toque na primeira noite.";
  if (selecao.fase === "entrada") {
    return `Começa ${diaCurto(selecao.entrada)}. Agora toque no dia em que o chalé fica livre.`;
  }
  const { saida } = selecao;
  return `A última noite é ${diaCurto(somarDias(saida, -1))}. O chalé fica livre ${diaCurto(saida)}.`;
}
