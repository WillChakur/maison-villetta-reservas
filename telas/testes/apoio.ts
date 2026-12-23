import { type APIRequestContext, expect, type Page } from "@playwright/test";
import type { components } from "../src/contrato";
import { type Dia, hoje, inicioDoMes, somarDias } from "../src/datas.ts";

export type Esquemas = components["schemas"];

// Cobre a maior estadia mínima da tabela de preços.
const NOITES = 4;

/** Onde a sessão da anfitriã fica entre os testes. A API só aceita cinco senhas a cada 15 minutos. */
export const SESSAO = "test-results/sessao.json";

/** Quatro noites livres, longe das agendas de exemplo. Outra execução pode ter ocupado o começo. */
export async function noitesLivres(
  request: APIRequestContext,
  chale: Esquemas["Chale"],
  aPartirDe = 70,
) {
  const resposta = await request.get("/api/v1/disponibilidade", { params: { chale } });
  const agenda: Esquemas["AgendaLigada"] = await resposta.json();
  let entrada = somarDias(hoje(), aPartirDe);
  for (const [primeira, saida] of agenda.ocupado) {
    if (primeira < somarDias(entrada, NOITES) && entrada < saida) entrada = saida;
  }
  return { entrada, saida: somarDias(entrada, NOITES) };
}

export const dia = (page: Page, qual: Dia) => page.locator(`[data-dia="${qual}"]`);

export async function mostrarMes(page: Page, qual: Dia) {
  await expect(page.getByRole("grid").first()).toBeVisible();
  while (!(await dia(page, qual).isVisible())) {
    await page.getByRole("button", { name: "Próximo mês" }).click();
  }
}

export async function escolherDatas(page: Page, entrada: Dia, saida: Dia) {
  await mostrarMes(page, entrada);
  await dia(page, entrada).click();
  await mostrarMes(page, saida);
  await dia(page, saida).click();
}

/** Anda pelo calendário só com as teclas, a partir do dia que tem o foco. */
export async function andarAte(page: Page, destino: Dia) {
  const atual = () => page.locator("[data-dia]:focus").getAttribute("data-dia");
  let lugar = (await atual()) ?? "";
  while (lugar !== destino) {
    const longe = inicioDoMes(lugar) < inicioDoMes(destino);
    await page.keyboard.press(longe ? "PageDown" : lugar < destino ? "ArrowRight" : "ArrowLeft");
    const novo = (await atual()) ?? "";
    expect(novo, `o foco não saiu de ${lugar}`).not.toBe(lugar);
    lugar = novo;
  }
}
