import { CHALES } from "../chales.ts";
import type { PedidoDaAnfitria } from "./api.ts";

export type Grupo = "esperando" | "confirmadas" | "bloqueios";

export const grupoDe = ({ origem, estado }: PedidoDaAnfitria): Grupo =>
  origem === "bloqueio" ? "bloqueios" : estado === "confirmada" ? "confirmadas" : "esperando";

type Textos = {
  titulo: string;
  /** O botão que cancela ou libera, a pergunta que ele abre e o que aparece depois. */
  desfazer: string;
  pergunta: (pedido: PedidoDaAnfitria) => string;
  consequencia: string;
  sim: string;
  feito: (pedido: PedidoDaAnfitria) => string;
};

export const GRUPOS: Record<Grupo, Textos> = {
  esperando: {
    titulo: "Esperando o sinal",
    desfazer: "Cancelar",
    pergunta: ({ codigo }) => `Cancelar o pedido ${codigo}?`,
    consequencia: "As datas ficam livres. Um pedido cancelado não volta.",
    sim: "Sim, cancelar",
    feito: ({ codigo }) => `Pedido ${codigo} cancelado.`,
  },
  confirmadas: {
    titulo: "Reservas confirmadas",
    desfazer: "Cancelar",
    pergunta: ({ codigo }) => `Cancelar a reserva ${codigo}?`,
    consequencia: "As datas ficam livres. Uma reserva cancelada não volta, então avise o hóspede.",
    sim: "Sim, cancelar",
    feito: ({ codigo }) => `Reserva ${codigo} cancelada.`,
  },
  bloqueios: {
    titulo: "Datas bloqueadas",
    desfazer: "Liberar",
    pergunta: () => "Liberar estas datas?",
    consequencia: "As noites voltam a aparecer livres para os hóspedes.",
    sim: "Sim, liberar",
    feito: ({ chale }) => `Datas liberadas no ${CHALES[chale].nome}.`,
  },
};
