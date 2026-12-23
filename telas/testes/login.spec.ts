import { expect, test } from "@playwright/test";
import { SESSAO } from "./apoio.ts";

const SENHA = process.env.ADMIN_SENHA ?? "senha-local-da-anfitria";

test("a senha errada é recusada, e a certa abre o painel sem expor a sessão", async ({
  page,
  context,
}) => {
  await page.goto("/painel/");
  const senha = page.getByLabel("Senha");
  await expect(senha).toBeFocused();
  await page.keyboard.type("não é esta");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("alert")).toHaveText("Senha errada.");

  await senha.fill(SENHA);
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Pedidos e reservas");
  await expect(page.getByRole("heading", { level: 1 })).toBeFocused();

  // Um script injetado na página não teria o que roubar.
  expect(await page.evaluate(() => document.cookie)).toBe("");
  const [sessao] = await context.cookies(`${page.url()}../api/v1/admin/pedidos`);
  expect(sessao).toMatchObject({ httpOnly: true, secure: true, sameSite: "Strict" });

  await context.storageState({ path: SESSAO });
});
