import type { Chale } from "./api.ts";

/** Um chalé novo na API não compila aqui até ganhar nome e descrição. */
export const CHALES: Record<Chale, { nome: string; descricao: string; icone: string }> = {
  maison: {
    nome: "Maison",
    descricao: "Cozinha e mesa para dois",
    icone: "M7 3v18M4.5 3v4.5a2.5 2.5 0 0 0 5 0V3M17 21V3c-2 1.5-3 4-3 7.5V13h3",
  },
  villetta: {
    nome: "Villetta",
    descricao: "Hidromassagem privativa",
    icone: "M3 12h18v2a5 5 0 0 1-5 5H8a5 5 0 0 1-5-5zM6 12V6a2 2 0 0 1 4 0M7 19l-1 2M17 19l1 2",
  },
  piemont: {
    nome: "Piemont",
    descricao: "Lareira e hidromassagem",
    icone:
      "M12.5 2.5c.8 4 6 6 6 11.5a6.5 6.5 0 0 1-13 0c0-2.5 1.3-4 2.5-5 .3 1.6 1.2 2.6 2.3 3-.6-3.5.2-7 2.2-9.5z",
  },
};

export const TODOS_OS_CHALES = Object.keys(CHALES) as Chale[];
