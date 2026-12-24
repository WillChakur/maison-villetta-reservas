import { type APIRequestContext, expect, type Page, test } from "@playwright/test";
import type { components } from "../src/contrato";
import { type Dia, hoje, inicioDoMes, somarDias } from "../src/datas.ts";

export type Esquemas = components["schemas"];

// Cobre a maior estadia mínima da tabela de preços.
const NOITES = 4;

// Depois das agendas de exemplo e antes do fim do calendário, que mostra 366 dias.
const COMECO = 70;
const DIAS_DE_TESTE = 290;

/** Onde a sessão da anfitriã fica entre os testes. A API só aceita cinco senhas a cada 15 minutos. */
export const SESSAO = "test-results/sessao.json";

/**
 * Quatro noites livres em todos os chalés pedidos, em um mês só, com a noite da saída também livre.
 *
 * Cada processo do Playwright procura em um trecho do calendário só dele. No mesmo trecho, outro
 * teste pegaria as noites antes de a página abrir.
 */
export async function noitesLivres(request: APIRequestContext, ...chales: Esquemas["Chale"][]) {
  const agendas = await Promise.all(
    chales.map(async (chale) => {
      const resposta = await request.get("/api/v1/disponibilidade", { params: { chale } });
      const { ocupado }: Esquemas["AgendaLigada"] = await resposta.json();
      return ocupado;
    }),
  );
  const ocupado = agendas.flat();
  const { config, parallelIndex } = test.info();
  const trecho = Math.floor(DIAS_DE_TESTE / config.workers);

  let entrada = somarDias(hoje(), COMECO + trecho * parallelIndex);
  while (!serve(entrada)) entrada = somarDias(entrada, 1);
  return { entrada, saida: somarDias(entrada, NOITES) };

  function serve(primeira: Dia) {
    const saida = somarDias(primeira, NOITES);
    return (
      inicioDoMes(primeira) === inicioDoMes(saida) &&
      !ocupado.some(([entra, sai]) => entra <= saida && primeira < sai)
    );
  }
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
