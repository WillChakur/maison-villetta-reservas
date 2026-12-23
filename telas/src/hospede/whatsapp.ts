import type { Chale } from "../api.ts";
import type { Selecao } from "../calendario/selecao.ts";
import { CHALES } from "../chales.ts";
import { contar, contarNoites, diaComAno } from "../datas.ts";

const TAMANHO_DO_NOME = 60;

/** Junta o nome à mensagem que a API montou. A API nunca recebe esse nome. */
export function assinar(link: string, nome: string): string {
  const limpo = nome.trim().replace(/\s+/g, " ").slice(0, TAMANHO_DO_NOME);
  return limpo ? link + encodeURIComponent(` Meu nome é ${limpo}.`) : link;
}

export const mensagemDoLink = (link: string) => new URL(link).searchParams.get("text") ?? "";

/** Para quando a API não responde: pergunta à anfitriã o que a tela não sabe dizer. */
export function linkDaPergunta(chale: Chale, selecao: Selecao): string {
  const { nome } = CHALES[chale];
  const mensagem =
    selecao.fase === "completa"
      ? `Olá! Gostaria de reservar o ${nome} de ${diaComAno(selecao.entrada)}, a ${diaComAno(selecao.saida)} (${contar(contarNoites(selecao.entrada, selecao.saida), "noite", "noites")}). As datas estão livres? Vim pelo site.`
      : `Olá! Gostaria de saber quais datas estão livres no ${nome}. Vim pelo site.`;
  return `https://wa.me/${import.meta.env.VITE_WHATSAPP_NUMERO}?text=${encodeURIComponent(mensagem)}`;
}
