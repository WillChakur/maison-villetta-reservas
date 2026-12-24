import { expect, type Page, test } from "@playwright/test";
import { diaCurto, somarDias } from "../src/datas.ts";
import { dia, type Esquemas, escolherDatas, mostrarMes, noitesLivres } from "./apoio.ts";

// Um teste por vez: eles dividem a mesma lista, e a API aceita dez pedidos por visitante.
test.describe.configure({ mode: "default" });

const MEIO_MINUTO = 30_000;
const TEMPO_DE_REACAO = 700;

async function pedir(page: Page, chale: Esquemas["Chale"]) {
  const datas = await noitesLivres(page.request, chale);
  const resposta = await page.request.post("/api/v1/pedidos", {
    data: { chale, ...datas, pessoas: 2 },
  });
  expect(resposta.status()).toBe(201);
  const { codigo }: Esquemas["PedidoCriado"] = await resposta.json();
  return { codigo, ...datas };
}

/** Um pedido fora do prazo, para os testes que não precisam da API de verdade. */
const pedidoDeExemplo = (
  mudancas: Partial<Esquemas["PedidoDaAnfitria"]>,
): Esquemas["PedidoDaAnfitria"] => ({
  codigo: "MV-7K2Q",
  origem: "direta",
  estado: "expirada",
  chale: "maison",
  entrada: "2027-03-01",
  saida: "2027-03-04",
  pessoas: 2,
  total: 1200,
  sinal: 600,
  criadoEm: "2026-12-01T14:02:00-03:00",
  expiraEm: null,
  ...mudancas,
});

/** O relógio da página só anda quando o teste manda. */
async function abrirPainel(page: Page) {
  await page.clock.install();
  await page.goto("/painel/");
  await expect(page.getByRole("heading", { name: "Pedidos e reservas" })).toBeVisible();
  await page.clock.pauseAt(new Date(Date.now() + 5_000));
}

const grupo = (page: Page, nome: string) => page.getByRole("region", { name: nome });
const reserva = (page: Page, nome: string, texto: string) =>
  grupo(page, nome).getByRole("listitem").filter({ hasText: texto });
const botao = (page: Page, nome: string) => page.getByRole("button", { name: nome });

test("o pedido feito na tela do hóspede aparece sozinho no painel", async ({ page, context }) => {
  await abrirPainel(page);
  const hospede = await context.newPage();
  const { entrada, saida } = await noitesLivres(page.request, "maison");
  await hospede.goto("/");
  await escolherDatas(hospede, entrada, saida);
  await hospede.getByRole("button", { name: "Guardar as datas" }).click();
  const codigo = await hospede.locator(".codigo").innerText();
  await expect(reserva(page, "Esperando o sinal", codigo)).toBeHidden();

  await page.clock.runFor(MEIO_MINUTO);
  await expect(reserva(page, "Esperando o sinal", codigo)).toContainText("4 noites para 2 pessoas");
  await expect(reserva(page, "Esperando o sinal", codigo)).toContainText("Datas guardadas até");
});

test("um pedido que chega na hora do toque não é confirmado no lugar do outro", async ({
  page,
}) => {
  const antigo = pedidoDeExemplo({ codigo: "MV-ANT9" });
  const novo = pedidoDeExemplo({ codigo: "MV-NQV8", criadoEm: "2026-12-01T14:03:00-03:00" });
  let lista = [antigo];
  const confirmados: string[] = [];
  await page.route("**/api/v1/admin/pedidos", (rota) => rota.fulfill({ json: lista }));
  await page.route("**/confirmar", (rota) => {
    confirmados.push(rota.request().url());
    return rota.fulfill({ json: { ...novo, estado: "confirmada" } });
  });
  await abrirPainel(page);
  const lugar = await botao(page, `Confirmar ${antigo.codigo}`).boundingBox();

  lista = [antigo, novo];
  await page.clock.runFor(MEIO_MINUTO);
  const doNovo = botao(page, `Confirmar ${novo.codigo}`);
  await expect(doNovo).toBeVisible();
  // O pedido novo entra em cima, e o botão dele fica onde estava o do antigo.
  expect(await doNovo.boundingBox()).toEqual(lugar);
  await doNovo.click();
  expect(confirmados).toEqual([]);

  await page.clock.runFor(TEMPO_DE_REACAO);
  await doNovo.click();
  await expect(page.getByRole("alert")).toHaveText(`Reserva ${novo.codigo} confirmada.`);
  expect(confirmados).toHaveLength(1);
});

test("dois toques seguidos e um segundo aparelho confirmam o mesmo pedido sem erro", async ({
  page,
  context,
}) => {
  const { codigo } = await pedir(page, "maison");
  const outro = await context.newPage();
  for (const aparelho of [page, outro]) {
    await abrirPainel(aparelho);
    await aparelho.clock.runFor(TEMPO_DE_REACAO);
  }
  await botao(page, `Confirmar ${codigo}`).dblclick();
  await expect(page.getByRole("alert")).toHaveText(`Reserva ${codigo} confirmada.`);
  await expect(reserva(page, "Reservas confirmadas", codigo)).toBeVisible();

  // Este ainda mostra o pedido esperando.
  await botao(outro, `Confirmar ${codigo}`).click();
  await expect(outro.getByRole("alert")).toHaveText(`Reserva ${codigo} confirmada.`);
  await expect(reserva(outro, "Reservas confirmadas", codigo)).toBeVisible();
});

test("cancelar pergunta antes, e só o sim cancela", async ({ page }) => {
  const { codigo, entrada, saida } = await pedir(page, "piemont");
  await abrirPainel(page);
  const esperando = reserva(page, "Esperando o sinal", codigo);
  const pergunta = page.getByRole("dialog", { name: `Cancelar o pedido ${codigo}?` });

  await botao(page, `Cancelar ${codigo}`).click();
  await expect(botao(page, "Não, manter")).toBeFocused();
  await botao(page, "Não, manter").click();
  await expect(pergunta).toBeHidden();
  await expect(esperando).toBeVisible();

  await botao(page, `Cancelar ${codigo}`).click();
  // O segundo toque de um toque duplo em Cancelar cairia aqui, antes de dar para ler.
  await botao(page, "Sim, cancelar").click();
  await expect(pergunta).toBeVisible();
  await page.clock.runFor(TEMPO_DE_REACAO);
  await botao(page, "Sim, cancelar").click();

  await expect(page.getByRole("alert")).toHaveText(`Pedido ${codigo} cancelado.`);
  await expect(page.getByRole("alert")).toBeFocused();
  await expect(esperando).toBeHidden();
  expect(await noitesLivres(page.request, "piemont")).toEqual({ entrada, saida });
});

test("as datas bloqueadas no calendário somem para o hóspede e voltam ao liberar", async ({
  page,
  context,
}) => {
  const { entrada } = await noitesLivres(page.request, "villetta");
  const saida = somarDias(entrada, 2);
  await abrirPainel(page);
  await page.getByRole("radio", { name: "Villetta" }).check();
  await escolherDatas(page, entrada, saida);
  await botao(page, "Bloquear 2 noites no Villetta").click();
  await expect(page.getByRole("alert")).toHaveText("Datas bloqueadas no Villetta.");
  await expect(dia(page, entrada)).toHaveAttribute("data-situacao", "bloqueada");

  const hospede = await context.newPage();
  expect(await comoOHospedeVe()).toEqual(["ocupada", "ocupada", "livre"]);

  await dia(page, entrada).click();
  await expect(page.getByRole("dialog", { name: "Liberar estas datas?" })).toBeVisible();
  await page.clock.runFor(TEMPO_DE_REACAO);
  await botao(page, "Sim, liberar").click();
  await expect(page.getByRole("alert")).toHaveText("Datas liberadas no Villetta.");
  await expect(dia(page, entrada)).toHaveAttribute("data-situacao", "livre");
  expect(await comoOHospedeVe()).toEqual(["livre", "livre", "livre"]);

  async function comoOHospedeVe() {
    await hospede.goto("/");
    await hospede.getByRole("radio", { name: "Villetta" }).check();
    const dias = [entrada, somarDias(entrada, 1), saida];
    const situacoes = [];
    for (const qual of dias) {
      await mostrarMes(hospede, qual);
      situacoes.push(await dia(hospede, qual).getAttribute("data-situacao"));
    }
    return situacoes;
  }
});

test("as datas marcadas em um chalé não voltam escolhidas no outro", async ({ page }) => {
  const { entrada } = await noitesLivres(page.request, "villetta", "piemont");
  const saida = somarDias(entrada, 2);
  const trocarPara = (chale: string) => page.getByRole("radio", { name: chale }).check();
  await abrirPainel(page);
  await trocarPara("Villetta");
  await escolherDatas(page, entrada, saida);
  // Antes de marcar, a escolha acompanha a troca, para a anfitriã comparar as mesmas noites.
  await trocarPara("Piemont");
  await expect(botao(page, "Bloquear 2 noites no Piemont")).toBeVisible();
  await trocarPara("Villetta");
  await botao(page, "Bloquear 2 noites no Villetta").click();
  await expect(page.getByRole("alert")).toHaveText("Datas bloqueadas no Villetta.");

  await trocarPara("Piemont");
  await expect(page.getByText("Toque na primeira noite.")).toBeVisible();
  await expect(botao(page, "Bloquear 2 noites no Piemont")).toBeHidden();

  await trocarPara("Villetta");
  await mostrarMes(page, entrada);
  await dia(page, entrada).click();
  await page.clock.runFor(TEMPO_DE_REACAO);
  await botao(page, "Sim, liberar").click();
  await expect(page.getByRole("alert")).toHaveText("Datas liberadas no Villetta.");
});

test("a venda fechada no WhatsApp entra como reserva confirmada e fecha as noites", async ({
  page,
}) => {
  const livres = await noitesLivres(page.request, "villetta");
  const saida = somarDias(livres.entrada, 2);
  await abrirPainel(page);
  await page.getByRole("radio", { name: "Villetta" }).check();
  await escolherDatas(page, livres.entrada, saida);
  await botao(page, "Anotar reserva de 2 noites no Villetta").click();
  await expect(page.getByRole("alert")).toHaveText("Reserva anotada no Villetta.");
  await expect(dia(page, livres.entrada)).toHaveAttribute("data-situacao", "ocupada");
  expect((await noitesLivres(page.request, "villetta")).entrada > livres.entrada).toBe(true);

  const anotada = reserva(
    page,
    "Reservas confirmadas",
    `${diaCurto(livres.entrada)}, a ${diaCurto(saida)}`,
  ).filter({ hasText: "Villetta" });
  await expect(anotada).toContainText("2 noites");
  await expect(anotada).not.toContainText("R$");
  const codigo = await anotada.locator(".codigo").innerText();
  await botao(page, `Cancelar ${codigo}`).click();
  await page.clock.runFor(TEMPO_DE_REACAO);
  await botao(page, "Sim, cancelar").click();
  await expect(page.getByRole("alert")).toHaveText(`Reserva ${codigo} cancelada.`);
  expect(await noitesLivres(page.request, "villetta")).toEqual(livres);
});

test("uma leitura lenta não traz de volta a lista de antes da confirmação", async ({ page }) => {
  const esperando = pedidoDeExemplo({});
  const confirmado = pedidoDeExemplo({ estado: "confirmada" });
  let soltar = () => {};
  const demora = new Promise<void>((resolver) => {
    soltar = resolver;
  });
  let leituras = 0;
  await page.route("**/api/v1/admin/pedidos", async (rota) => {
    const vez = ++leituras;
    if (vez === 2) await demora;
    await rota.fulfill({ json: [vez > 2 ? confirmado : esperando] });
  });
  await page.route("**/confirmar", (rota) => rota.fulfill({ json: confirmado }));
  await abrirPainel(page);
  await page.clock.runFor(MEIO_MINUTO);
  // O relógio já andou na página, mas a leitura ainda pode estar a caminho daqui.
  await expect.poll(() => leituras).toBe(2);

  await botao(page, `Confirmar ${esperando.codigo}`).click();
  const nasConfirmadas = reserva(page, "Reservas confirmadas", esperando.codigo);
  await expect(nasConfirmadas).toBeVisible();
  const atrasada = page.waitForResponse("**/api/v1/admin/pedidos");
  soltar();
  await (await atrasada).finished();
  // Nada deve mudar, então não há o que esperar aparecer.
  await page.waitForTimeout(200);
  await expect(nasConfirmadas).toBeVisible();
});

test("um pedido que perdeu as datas diz à anfitriã o que fazer", async ({ page }) => {
  const pedido = pedidoDeExemplo({ codigo: "MV-7K2Q" });
  const erro: Esquemas["Erro"] = { erro: true, codigo: "datas_ocupadas", mensagem: "Outra frase." };
  await page.route("**/api/v1/admin/pedidos", (rota) => rota.fulfill({ json: [pedido] }));
  await page.route("**/confirmar", (rota) => rota.fulfill({ status: 409, json: erro }));
  await abrirPainel(page);
  await expect(reserva(page, "Esperando o sinal", pedido.codigo)).toContainText(
    "O prazo terminou. Pedido feito em 01/12 às 14h02",
  );
  await page.clock.runFor(TEMPO_DE_REACAO);
  await botao(page, `Confirmar ${pedido.codigo}`).click();

  await expect(page.getByRole("alert")).toContainText("já têm outra reserva");
  await expect(reserva(page, "Esperando o sinal", pedido.codigo)).toBeVisible();
});

test("com a API parada, o painel explica e abre quando ela volta", async ({ page }) => {
  await page.route("**/api/**", (rota) => rota.fulfill({ status: 502 }));
  await page.goto("/painel/");
  await expect(page.getByRole("alert")).toContainText("O sistema de reservas não respondeu");
  await page.unroute("**/api/**");
  await botao(page, "Tentar agora").click();
  await expect(page.getByRole("heading", { name: "Pedidos e reservas" })).toBeVisible();
});

test("quando a API cai, a lista continua na tela com um aviso e depois se recupera", async ({
  page,
}) => {
  await abrirPainel(page);
  const aviso = page.getByText("O sistema não está respondendo");
  await page.route("**/api/**", (rota) => rota.fulfill({ status: 502 }));
  await page.clock.runFor(MEIO_MINUTO);
  await expect(aviso).toBeVisible();
  await expect(page.getByRole("heading", { name: "Reservas confirmadas" })).toBeVisible();

  await page.unroute("**/api/**");
  await page.clock.runFor(MEIO_MINUTO);
  await expect(aviso).toBeHidden();
});

test("quando a sessão vence, o painel volta ao login", async ({ page, context }) => {
  await abrirPainel(page);
  // O navegador apaga o cookie sozinho depois de 12 horas.
  await context.clearCookies();
  await page.clock.runFor(MEIO_MINUTO);
  await expect(page.getByRole("alert")).toHaveText("Sua sessão terminou. Entre de novo.");
  await expect(page.getByLabel("Senha")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Pedidos e reservas" })).toBeHidden();
});

test("sair volta ao login, e recarregar não abre o painel", async ({ page }) => {
  await page.goto("/painel/");
  await botao(page, "Sair").click();
  await expect(page.getByLabel("Senha")).toBeVisible();
  await expect(page.getByRole("alert")).toBeHidden();
  await page.reload();
  await expect(page.getByLabel("Senha")).toBeVisible();
});
