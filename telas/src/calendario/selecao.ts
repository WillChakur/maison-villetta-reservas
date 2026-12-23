import type { Dia } from "../datas.ts";

/** Noites ocupadas de primeira até a véspera da saída. O dia da saída fica livre. */
export type Periodo = readonly [primeira: Dia, saida: Dia];

/** O que a agenda permite escolher. O último dia só serve para sair. */
export type Janela = { hoje: Dia; fim: Dia; ocupado: readonly Periodo[] };

export type Selecao =
  | { fase: "vazia" }
  | { fase: "entrada"; entrada: Dia }
  | { fase: "completa"; entrada: Dia; saida: Dia };

export const NADA: Selecao = { fase: "vazia" };

export type Situacao = "livre" | "ocupada" | "bloqueada" | "so-saida" | "fora";

/** O dia mais distante em que dá para sair sem passar por uma noite ocupada.
 *
 * Quem sai deixa o chalé de manhã e quem chega entra à tarde. Por isso a primeira noite ocupada
 * depois da entrada ainda serve como dia de saída.
 */
export function ultimaSaida(entrada: Dia, janela: Janela): Dia {
  return janela.ocupado.find(([primeira]) => primeira > entrada)?.[0] ?? janela.fim;
}

export function situacaoDoDia(dia: Dia, selecao: Selecao, janela: Janela): Situacao {
  if (dia < janela.hoje || dia > janela.fim) return "fora";
  const ocupada = janela.ocupado.some(([primeira, saida]) => primeira <= dia && dia < saida);
  if (!ocupada && dia < janela.fim) return "livre";
  if (serveDeSaida(dia, selecao, janela)) return "so-saida";
  return ocupada ? "ocupada" : "fora";
}

/** As datas continuam livres nesta agenda? Muda quando troca o chalé ou quando alguém reserva. */
export function cabe(selecao: Selecao, janela: Janela): boolean {
  if (selecao.fase === "vazia") return true;
  if (situacaoDoDia(selecao.entrada, NADA, janela) !== "livre") return false;
  return selecao.fase === "entrada" || selecao.saida <= ultimaSaida(selecao.entrada, janela);
}

/** O primeiro toque marca a entrada e o segundo, a saída. Um dia que não serve não muda nada. */
export function escolher(dia: Dia, selecao: Selecao, janela: Janela): Selecao {
  if (selecao.fase === "entrada") {
    if (dia === selecao.entrada) return NADA;
    if (serveDeSaida(dia, selecao, janela)) {
      return { fase: "completa", entrada: selecao.entrada, saida: dia };
    }
  }
  return situacaoDoDia(dia, selecao, janela) === "livre"
    ? { fase: "entrada", entrada: dia }
    : selecao;
}

function serveDeSaida(dia: Dia, selecao: Selecao, janela: Janela): boolean {
  if (selecao.fase === "completa") return dia === selecao.saida;
  return (
    selecao.fase === "entrada" &&
    dia > selecao.entrada &&
    dia <= ultimaSaida(selecao.entrada, janela)
  );
}
