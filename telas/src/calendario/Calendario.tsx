import { type KeyboardEvent, useEffect, useRef, useState, useSyncExternalStore } from "react";
import {
  type Dia,
  diaCompleto,
  diaDaSemana,
  inicioDoMes,
  mesmoDiaEmOutroMes,
  mesPorExtenso,
  somarDias,
  somarMeses,
} from "../datas.ts";
import type { Selecao, Situacao } from "./selecao.ts";

type Props = {
  primeiro: Dia;
  ultimo: Dia;
  selecao: Selecao;
  situacao: (dia: Dia) => Situacao;
  nota?: (dia: Dia) => Nota | undefined;
  aoEscolher: (dia: Dia) => void;
};

/** O que aparece embaixo do número do dia. O tipo vai para o CSS. */
export type Nota = { texto: string; leitura: string; tipo: string };

const SEMANA = ["domingo", "segunda", "terça", "quarta", "quinta", "sexta", "sábado"];

const LEITURA: Record<Situacao, string> = {
  livre: "",
  ocupada: ", ocupada",
  bloqueada: ", bloqueada",
  "so-saida": ", só para a saída",
  fora: ", fora da agenda",
};

const PONTA = { entrada: ", entrada", saida: ", saída" };

const TECLAS: Record<string, (dia: Dia) => Dia> = {
  ArrowLeft: (dia) => somarDias(dia, -1),
  ArrowRight: (dia) => somarDias(dia, 1),
  ArrowUp: (dia) => somarDias(dia, -7),
  ArrowDown: (dia) => somarDias(dia, 7),
  Home: (dia) => somarDias(dia, -diaDaSemana(dia)),
  End: (dia) => somarDias(dia, 6 - diaDaSemana(dia)),
  PageUp: (dia) => mesmoDiaEmOutroMes(dia, -1),
  PageDown: (dia) => mesmoDiaEmOutroMes(dia, 1),
};

/** Um mês no celular e dois no computador. Só um dia recebe o Tab, e as setas andam pelos outros. */
export function Calendario({ primeiro, ultimo, selecao, situacao, nota, aoEscolher }: Props) {
  const quantos = useCabemDoisMeses() ? 2 : 1;
  const [foco, setFoco] = useState({
    dia: selecao.fase === "vazia" ? primeiro : selecao.entrada,
    pelaTecla: false,
  });
  const [mes, setMes] = useState(inicioDoMes(foco.dia));
  const calendario = useRef<HTMLDivElement>(null);

  const menorMes = inicioDoMes(primeiro);
  const maiorMes = somarMeses(ultimo, 1 - quantos);
  const visiveis = Array.from({ length: quantos }, (_, n) => somarMeses(mes, n));
  const focoVisivel = visiveis.includes(inicioDoMes(foco.dia));
  const diaDoTab = focoVisivel ? foco.dia : mes < primeiro ? primeiro : mes;

  useEffect(() => {
    if (!foco.pelaTecla) return;
    calendario.current?.querySelector<HTMLElement>(`[data-dia="${foco.dia}"]`)?.focus();
  }, [foco]);

  function trocarMes(meses: number) {
    const novo = somarMeses(mes, meses);
    if (novo >= menorMes && novo <= maiorMes) setMes(novo);
  }

  function aoTeclar(evento: KeyboardEvent) {
    const destino = TECLAS[evento.key]?.(diaDoTab);
    if (!destino) return;
    evento.preventDefault();
    const dia = destino < primeiro ? primeiro : destino > ultimo ? ultimo : destino;
    const mesDoDia = inicioDoMes(dia);
    setFoco({ dia, pelaTecla: true });
    if (mesDoDia < mes) setMes(mesDoDia);
    else if (!visiveis.includes(mesDoDia)) setMes(somarMeses(mesDoDia, 1 - quantos));
  }

  return (
    <div className="calendario" ref={calendario}>
      <button
        type="button"
        className="calendario-seta"
        aria-label="Mês anterior"
        aria-disabled={mes <= menorMes}
        onClick={() => trocarMes(-1)}
      >
        <Seta para="esquerda" />
      </button>
      <button
        type="button"
        className="calendario-seta calendario-seta-direita"
        aria-label="Próximo mês"
        aria-disabled={mes >= maiorMes}
        onClick={() => trocarMes(1)}
      >
        <Seta para="direita" />
      </button>
      <p className="so-leitor" aria-live="polite">
        {visiveis.map(mesPorExtenso).join(" e ")}
      </p>
      {visiveis.map((inicio) => (
        // biome-ignore lint/a11y/noNoninteractiveElementToInteractiveRole: as setas andam pelos dias, e com o papel grid o leitor de tela entrega essas teclas à página
        <table key={inicio} className="mes" role="grid">
          <caption>{mesPorExtenso(inicio)}</caption>
          <thead>
            <tr>
              {SEMANA.map((dia) => (
                <th key={dia} scope="col" abbr={dia}>
                  {dia.charAt(0)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {semanasDoMes(inicio).map((semana) => (
              <tr key={semana[0]}>
                {semana.map((dia) =>
                  inicioDoMes(dia) === inicio ? (
                    <td key={dia}>
                      <BotaoDoDia
                        dia={dia}
                        situacao={situacao(dia)}
                        nota={nota?.(dia)}
                        selecao={selecao}
                        recebeOTab={dia === diaDoTab}
                        aoTeclar={aoTeclar}
                        aoEscolher={() => {
                          setFoco({ dia, pelaTecla: false });
                          aoEscolher(dia);
                        }}
                      />
                    </td>
                  ) : (
                    <td key={dia} />
                  ),
                )}
              </tr>
            ))}
          </tbody>
        </table>
      ))}
    </div>
  );
}

type PropsDoDia = {
  dia: Dia;
  situacao: Situacao;
  nota: Nota | undefined;
  selecao: Selecao;
  recebeOTab: boolean;
  aoTeclar: (evento: KeyboardEvent) => void;
  aoEscolher: () => void;
};

function BotaoDoDia(props: PropsDoDia) {
  const { dia, situacao, nota, selecao, recebeOTab, aoTeclar, aoEscolher } = props;
  const papel = papelNaSelecao(dia, selecao);
  const serve = situacao !== "ocupada" && situacao !== "fora";
  const ponta = papel === "entrada" || papel === "saida";
  const leitura = nota?.leitura ?? (ponta ? PONTA[papel] : LEITURA[situacao]);
  return (
    <button
      type="button"
      className="dia"
      data-dia={dia}
      data-situacao={situacao}
      data-papel={papel}
      tabIndex={recebeOTab ? 0 : -1}
      // Não usa disabled: as setas precisam passar pelos dias ocupados.
      aria-disabled={!serve}
      aria-pressed={ponta}
      aria-label={`${diaCompleto(dia)}${leitura}`}
      onKeyDown={aoTeclar}
      onClick={serve ? aoEscolher : undefined}
    >
      <span>{Number(dia.slice(8))}</span>
      {nota && <small data-tipo={nota.tipo}>{nota.texto}</small>}
    </button>
  );
}

function papelNaSelecao(dia: Dia, selecao: Selecao) {
  if (selecao.fase === "vazia") return undefined;
  if (dia === selecao.entrada) return "entrada";
  if (selecao.fase === "entrada") return undefined;
  if (dia === selecao.saida) return "saida";
  return selecao.entrada < dia && dia < selecao.saida ? "meio" : undefined;
}

/** As semanas que tocam o mês, de domingo a sábado, com os dias dos meses vizinhos. */
function semanasDoMes(inicio: Dia): Dia[][] {
  const fim = somarMeses(inicio, 1);
  const semanas: Dia[][] = [];
  let domingo = somarDias(inicio, -diaDaSemana(inicio));
  while (domingo < fim) {
    const primeiro = domingo;
    semanas.push(Array.from({ length: 7 }, (_, n) => somarDias(primeiro, n)));
    domingo = somarDias(domingo, 7);
  }
  return semanas;
}

const CABEM_DOIS = matchMedia("(min-width: 48rem)");

function useCabemDoisMeses(): boolean {
  return useSyncExternalStore(
    (avisar) => {
      CABEM_DOIS.addEventListener("change", avisar);
      return () => CABEM_DOIS.removeEventListener("change", avisar);
    },
    () => CABEM_DOIS.matches,
  );
}

function Seta({ para }: { para: "esquerda" | "direita" }) {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <path d={para === "esquerda" ? "M15 5l-7 7 7 7" : "M9 5l7 7-7 7"} />
    </svg>
  );
}
