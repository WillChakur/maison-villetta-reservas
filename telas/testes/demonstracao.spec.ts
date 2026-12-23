import { expect, test } from "@playwright/test";
import { escolherDatas, noitesLivres } from "./apoio.ts";

test("quem visita faz um pedido, não sai para o WhatsApp e confirma no painel", async ({
  page,
  request,
}) => {
  const { entrada, saida } = await noitesLivres(request, "maison");
  await page.goto("/");
  await expect(page.getByRole("complementary")).toContainText("Nenhuma reserva feita aqui");

  await escolherDatas(page, entrada, saida);
  await page.getByLabel("Seu nome").fill("Fulana de Teste");
  await page.getByRole("button", { name: "Guardar as datas" }).click();
  const codigo = await page.locator(".codigo").innerText();
  await expect(page.getByRole("blockquote")).toContainText(codigo);
  await expect(page.getByRole("blockquote")).toContainText("Meu nome é Fulana de Teste.");
  expect(await page.content()).not.toContain("wa.me");

  await page.getByRole("link", { name: "Ver o pedido no painel" }).click();
  await expect(page.getByRole("complementary")).toContainText("Os pedidos são inventados");
  await expect(page.getByText("A senha da demonstração é")).toBeVisible();
  await page.getByRole("button", { name: "Entrar" }).click();
  // Os seis pedidos e o bloqueio de exemplo, mais o que acabou de chegar.
  const itens = page.getByRole("region").getByRole("listitem");
  await expect(itens.filter({ hasText: codigo })).toContainText("Datas guardadas até");
  expect(await itens.count()).toBeGreaterThanOrEqual(8);

  // O painel ignora um toque logo depois de abrir a lista. Uma pessoa tocaria de novo.
  await expect(async () => {
    await page.getByRole("button", { name: `Confirmar ${codigo}` }).click({ timeout: 1_000 });
    await expect(page.getByRole("alert")).toBeVisible({ timeout: 1_000 });
  }).toPass();
  await expect(page.getByRole("alert")).toHaveText(`Reserva ${codigo} confirmada.`);
});

test("sem a API, a tela mostra a prévia da pergunta e também não abre o WhatsApp", async ({
  page,
}) => {
  await page.route("**/api/**", (rota) => rota.abort());
  await page.goto("/");
  await expect(page.getByRole("blockquote")).toContainText("quais datas estão livres");
  await expect(page.getByText("A demonstração não abre o WhatsApp")).toBeVisible();
  expect(await page.content()).not.toContain("wa.me");
});
