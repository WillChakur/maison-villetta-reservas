import type { Resultado } from "../api.ts";
import type { PedidoDaAnfitria } from "./api.ts";

export type TelaAberta = {
  nome: "aberta";
  pedidos: PedidoDaAnfitria[];
  /** Quando a lista mudou pela última vez, em performance.now(). */
  mudouEm: number;
  semResposta: boolean;
};

export type Tela =
  { nome: "abrindo" } | { nome: "login"; aviso: string } | { nome: "fora" } | TelaAberta;

/** O que mostrar depois de ler a lista. Só a API sabe se a sessão ainda vale. */
export function depoisDeLer(tela: Tela, lista: Resultado<PedidoDaAnfitria[]>, agora: number): Tela {
  const aberta = tela.nome === "aberta";
  if (lista.tipo === "recusa") {
    return { nome: "login", aviso: aberta ? "Sua sessão terminou. Entre de novo." : "" };
  }
  if (lista.tipo === "fora") return aberta ? { ...tela, semResposta: true } : { nome: "fora" };
  const igual = aberta && JSON.stringify(tela.pedidos) === JSON.stringify(lista.dados);
  return {
    nome: "aberta",
    pedidos: lista.dados,
    mudouEm: igual ? tela.mudouEm : agora,
    semResposta: false,
  };
}
