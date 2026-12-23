import type { PedidoCriado } from "../api.ts";

export type PedidoGuardado = PedidoCriado & {
  pessoas: number;
  /** O link do WhatsApp, já com o nome do hóspede. */
  link: string;
  /** O fim do prazo no relógio do aparelho, que pode estar errado. */
  venceEm: number;
};

// Troque o número quando o formato mudar, para a página nova não ler um pedido antigo.
const CHAVE = "pedido-1";

/** Abrir o WhatsApp pode descarregar a aba no celular. O pedido precisa estar aqui na volta. */
export function recuperarPedido(): PedidoGuardado | null {
  try {
    return JSON.parse(sessionStorage.getItem(CHAVE) ?? "null");
  } catch {
    return null;
  }
}

export function guardarPedido(pedido: PedidoGuardado | null): void {
  try {
    if (pedido) sessionStorage.setItem(CHAVE, JSON.stringify(pedido));
    else sessionStorage.removeItem(CHAVE);
  } catch {
    // Um navegador que bloqueia o armazenamento só perde o pedido ao recarregar a aba.
  }
}
