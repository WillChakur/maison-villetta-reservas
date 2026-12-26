import { expect, type Page, test } from "@playwright/test";
import { diaCurto, hoje, somarDias } from "../src/datas.ts";
import { lerReais } from "../src/dinheiro.ts";
import { dia, type Esquemas, escolherDatas, mostrarMes, noitesLivres } from "./apoio.ts";

// Um teste por vez: eles dividem os descontos de cada chalé.
test.describe.configure({ mode: "default" });

const NO_AR = "O site mostra em até um minuto.";

const campo = (page: Page) => page.getByLabel(/^Preço (de cada noite )?no Airbnb$/);
const botao = (page: Page, nome: string) => page.getByRole("button", { name: nome });
const preco = (page: Page, qual: string) => dia(page, qual).locator("small");

async function abrirPrecos(page: Page, chale: string) {
  await page.goto("/painel/#precos");
  await page.getByRole("radio", { name: chale }).check();
  await expect(page.getByRole("heading", { name: `Cada noite no ${chale}` })).toBeVisible();
}

test("o preço copiado do Airbnb aparece na conta do hóspede e pode voltar à tabela", async ({
  page,
  context,
}) => {
  const { entrada, saida } = await noitesLivres(page.request, "villetta");
  const ultima = somarDias(saida, -1);
  await abrirPrecos(page, "Villetta");
  await mostrarMes(page, entrada);

  await dia(page, entrada).click();
  await dia(page, ultima).click();
  await campo(page).fill("1.234,10");
  await botao(page, "Guardar 4 noites").click();
  await expect(page.getByRole("alert")).toHaveText(
    `Guardado no Villetta: de ${diaCurto(entrada)} a ${diaCurto(ultima)} por R$ 1.234,10. ${NO_AR}`,
  );
  await expect(dia(page, ultima)).toHaveAccessibleName(/R\$\s1\.234,10, copiado do Airbnb$/);

  const hospede = await context.newPage();
  await hospede.goto("/");
  await hospede.getByRole("radio", { name: "Villetta" }).check();
  await escolherDatas(hospede, entrada, saida);
  // São R$ 4.936,40. Como no Airbnb, o total sobe para o real inteiro.
  await expect(hospede.locator(".preco-total")).toContainText("R$ 4.937");

  await dia(page, entrada).click();
  await dia(page, ultima).click();
  await botao(page, "Voltar ao preço da tabela").click();
  await expect(page.getByRole("alert")).toContainText("De volta à tabela no Villetta");
  await expect(preco(page, entrada)).toHaveAttribute("data-tipo", "tabela");
  await expect(preco(page, entrada)).not.toHaveText("1.235");
});

test("um mês se copia em sequência, sem perder o que foi digitado antes da resposta", async ({
  page,
}) => {
  const { entrada } = await noitesLivres(page.request, "piemont");
  const noites = [0, 1, 2].map((n) => somarDias(entrada, n));
  await page.route("**/noites", async (rota) => {
    await new Promise((seguir) => setTimeout(seguir, 300));
    await rota.continue();
  });
  await abrirPrecos(page, "Piemont");
  await mostrarMes(page, entrada);

  await dia(page, entrada).click();
  await campo(page).focus();
  await page.keyboard.type("501\n502", { delay: 10 });
  await expect(preco(page, entrada)).toHaveText("501");
  await expect(campo(page)).toHaveValue("502");
  await page.keyboard.press("Enter");
  await expect(preco(page, noites[1] ?? "")).toHaveText("502");
  await expect(botao(page, `Guardar ${diaCurto(noites[2] ?? "")}`)).toBeVisible();

  // A noite que veio sozinha não vira o começo de uma escolha maior.
  await dia(page, somarDias(entrada, 3)).click();
  await expect(botao(page, `Guardar ${diaCurto(somarDias(entrada, 3))}`)).toBeVisible();
  await devolver(page, "piemont", entrada, 3);
});

test("várias noites mudam juntas, com outro preço na sexta e no sábado", async ({ page }) => {
  const { entrada } = await noitesLivres(page.request, "maison");
  const semana = Array.from({ length: 7 }, (_, n) => somarDias(entrada, n));
  await abrirPrecos(page, "Maison");
  await mostrarMes(page, entrada);
  await dia(page, entrada).click();
  await mostrarMes(page, semana.at(-1) ?? "");
  await dia(page, semana.at(-1) ?? "").click();
  await expect(page.getByText(`7 noites, de ${diaCurto(entrada)}`)).toBeVisible();

  await campo(page).fill("350");
  await page.getByLabel("Sexta e sábado, se for outro").fill("R$ 460");
  await botao(page, "Guardar 7 noites").click();
  await expect(page.getByRole("alert")).toContainText("por R$ 350, sexta e sábado por R$ 460.");

  const { maison }: Record<string, Esquemas["PrecosDoChale"]> = await (
    await page.request.get("/api/v1/precos")
  ).json();
  const caros = semana.filter((noite) => maison?.noites[noite] === 460).map(diaCurto);
  expect(caros.map((nome) => nome.split(",")[0]).sort()).toEqual(["sexta", "sábado"]);
  expect(semana.filter((noite) => maison?.noites[noite] === 350)).toHaveLength(5);
  await devolver(page, "maison", entrada, 7);
});

test("um valor estranho não muda nada e diz o que fazer", async ({ page }) => {
  const { entrada } = await noitesLivres(page.request, "villetta");
  await abrirPrecos(page, "Villetta");
  await mostrarMes(page, entrada);
  const antes = await preco(page, entrada).innerText();
  await dia(page, entrada).click();

  await campo(page).fill("570.5");
  await campo(page).press("Enter");
  await expect(page.getByRole("alert")).toContainText("Não entendi o valor");
  await campo(page).fill("57");
  await campo(page).press("Enter");
  await expect(page.getByRole("alert")).toHaveText("O preço da noite vai de R$ 100 a R$ 5.000.");
  await expect(campo(page)).toHaveValue("57");
  await expect(preco(page, entrada)).toHaveText(antes);
});

test("o desconto de última hora já aparece nas noites próximas, como no Airbnb", async ({
  page,
}) => {
  const amanha = somarDias(hoje(), 1);
  await abrirPrecos(page, "Piemont");
  await mudarDescontos(page, { semana: "15", ultimaHora: "10" });
  await expect(page.getByText("15% em 7 noites ou mais e 10% nas noites dos próx")).toBeVisible();

  await mostrarMes(page, amanha);
  await dia(page, amanha).click();
  await campo(page).fill("540");
  await campo(page).press("Enter");
  await expect(preco(page, amanha)).toHaveText("540");
  await mudarDescontos(page, { semana: "0", ultimaHora: "0" });
  await expect(preco(page, amanha)).toHaveText("600");
  await expect(page.getByText("Sem desconto por semana e sem desconto de última")).toBeVisible();
  await devolver(page, "piemont", amanha, 1);
});

test("a parte aberta fica no endereço", async ({ page }) => {
  await page.goto("/painel/");
  await expect(page.getByRole("heading", { name: "Pedidos e reservas" })).toBeVisible();
  await page.getByRole("link", { name: "Preços" }).click();
  await expect(page.getByRole("heading", { name: "Preços do site" })).toBeVisible();

  await page.reload();
  await expect(page.getByRole("link", { name: "Preços" })).toHaveAttribute("aria-current", "page");
  await expect(page.getByRole("heading", { name: "Preços do site" })).toBeVisible();
  await page.goBack();
  await expect(page.getByRole("heading", { name: "Pedidos e reservas" })).toBeVisible();
});

test("se a sessão vence no meio, os preços voltam ao login", async ({ page, context }) => {
  await abrirPrecos(page, "Maison");
  await context.clearCookies();
  await dia(page, hoje()).click();
  await campo(page).fill("400");
  await campo(page).press("Enter");

  await expect(page.getByRole("alert")).toHaveText("Sua sessão terminou. Entre de novo.");
  await expect(page.getByLabel("Senha")).toBeVisible();
});

test("os preços são lidos como se escrevem no Brasil", () => {
  const textos = ["685", "1.888", "948,64", " R$ 1.234,5 ", "12.345.678"];
  expect(textos.map(lerReais)).toEqual([685, 1888, 948.64, 1234.5, 12_345_678]);
  for (const duvida of ["", "570.5", "1.88", "1,888", "-57", "5e2", "570 reais"]) {
    expect(lerReais(duvida), duvida).toBeNull();
  }
});

async function mudarDescontos(page: Page, novos: { semana: string; ultimaHora: string }) {
  await page.getByText("Mudar os descontos").click();
  await page.getByLabel("Desconto semanal").fill(novos.semana);
  await page.getByLabel("Desconto de última hora").fill(novos.ultimaHora);
  await botao(page, "Guardar os descontos").click();
  await expect(page.getByRole("alert")).toContainText("Descontos do Piemont guardados.");
}

async function devolver(page: Page, chale: string, entrada: string, noites: number) {
  const resposta = await page.request.delete(`/api/v1/admin/precos/${chale}/noites`, {
    params: { entrada, saida: somarDias(entrada, noites) },
  });
  expect(resposta.status()).toBe(200);
}
