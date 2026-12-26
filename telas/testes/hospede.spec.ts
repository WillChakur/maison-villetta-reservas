import { expect, type Route, test } from "@playwright/test";
import { hoje, somarDias, somarMeses } from "../src/datas.ts";
import { andarAte, dia, type Esquemas, escolherDatas, noitesLivres } from "./apoio.ts";

const MEIA_HORA = 30 * 60_000;

/** O que a API responde, para os testes que não precisam gravar um pedido. */
const pedidoCriado = (vence: number): Esquemas["PedidoCriado"] => ({
  codigo: "MV-7K2Q",
  expiraEm: new Date(vence).toISOString(),
  whatsappBaseUrl: "https://wa.me/5511900000000?text=Ol%C3%A1",
  cotacao: {
    chale: "maison",
    entrada: "2027-03-01",
    saida: "2027-03-03",
    noites: 2,
    minimoNoites: 1,
    disponivel: true,
    primeiraNoiteOcupada: null,
    linhas: [{ rotulo: "Diária", noites: 2, diaria: 340, subtotal: 680 }],
    desconto: null,
    limpeza: 0,
    total: 680,
    sinal: 340,
  },
});

test("reserva inteira só com o teclado, e o nome não sai do navegador", async ({
  page,
  request,
}) => {
  const { entrada, saida } = await noitesLivres(request, "maison");
  const requisicoes: string[] = [];
  page.on("request", (r) => requisicoes.push(`${r.method()} ${r.url()} ${r.postData() ?? ""}`));

  await page.goto("/");
  await page.keyboard.press("Tab");
  await expect(page.getByRole("radio", { name: "Maison" })).toBeFocused();
  // Do chalé ao dia de hoje são três paradas: o chalé e as duas setas dos meses.
  await expect(page.getByRole("grid")).toBeVisible();
  for (let parada = 0; parada < 3; parada++) await page.keyboard.press("Tab");
  await andarAte(page, entrada);
  await page.keyboard.press("Enter");
  await expect(page.getByText("Agora escolha o dia da saída")).toBeVisible();
  await andarAte(page, saida);
  await page.keyboard.press("Enter");
  await expect(page.getByText("São 4 noites")).toBeVisible();
  await expect(page.getByText("Total")).toBeVisible();

  await page.keyboard.press("Tab");
  await expect(page.getByRole("radio", { name: "2 pessoas" })).toBeFocused();
  await page.keyboard.press("Tab");
  await page.keyboard.type("Fulana de Teste");
  await page.keyboard.press("Enter");

  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Suas datas estão guardadas");
  await expect(page.getByRole("heading", { level: 1 })).toBeFocused();
  await expect(page.getByRole("timer")).toHaveText(/faltam (30:00|29:\d\d)/);
  await page.keyboard.press("Tab");
  const enviar = page.getByRole("link", { name: "Enviar pelo WhatsApp" });
  await expect(enviar).toBeFocused();

  const codigo = await page.locator(".codigo").innerText();
  const mensagem = new URL((await enviar.getAttribute("href")) ?? "").searchParams.get("text");
  expect(codigo).toMatch(/^MV-[2-9A-Z]{4}$/);
  expect(mensagem).toContain(codigo);
  expect(mensagem).toContain("Meu nome é Fulana de Teste.");
  await expect(page.getByRole("blockquote")).toHaveText(mensagem ?? "");

  const pedido = requisicoes.find((r) => r.startsWith("POST"));
  expect(pedido).toContain(JSON.stringify({ chale: "maison", entrada, saida, pessoas: 2 }));
  expect(requisicoes.filter((r) => /fulana/i.test(decodeURIComponent(r)))).toEqual([]);
});

test("o foco acompanha o calendário na volta a um mês já visitado", async ({ page }) => {
  const mesQueVem = somarMeses(hoje(), 1);
  await page.goto("/");
  await dia(page, hoje()).focus();
  await andarAte(page, mesQueVem);
  await page.getByRole("button", { name: "Próximo mês" }).press("Enter");
  await page.keyboard.press("Tab");
  await expect(dia(page, somarMeses(mesQueVem, 1))).toBeFocused();

  await page.keyboard.press("PageUp");
  await expect(dia(page, mesQueVem)).toBeFocused();
});

test("a estadia pode atravessar a virada do mês", async ({ page }) => {
  const virada = somarMeses(hoje(), 2);
  const [entrada, saida] = [somarDias(virada, -2), somarDias(virada, 1)];
  const json: Esquemas["AgendaLigada"] = {
    chale: "maison",
    agenda: true,
    atualizadoEm: new Date().toISOString(),
    ocupado: [],
  };
  await page.route("**/api/v1/disponibilidade*", (rota) => rota.fulfill({ json }));
  // O preço fica calculando: aqui só interessa o calendário.
  await page.route("**/api/v1/cotacao*", () => {});
  await page.goto("/");
  await escolherDatas(page, entrada, saida);

  await expect(page.getByText("São 3 noites")).toBeVisible();
  await expect(dia(page, virada)).toHaveAttribute("data-papel", "meio");
  await page.getByRole("button", { name: "Mês anterior" }).click();
  await expect(dia(page, entrada)).toHaveAttribute("data-papel", "entrada");
});

test("duas abas disputam as mesmas datas, e a que perde volta ao calendário atualizado", async ({
  context,
  request,
}) => {
  const { entrada, saida } = await noitesLivres(request, "villetta");
  const [ganha, perde] = [await context.newPage(), await context.newPage()];
  for (const aba of [ganha, perde]) {
    await aba.goto("/");
    await aba.getByRole("radio", { name: "Villetta" }).check();
    await escolherDatas(aba, entrada, saida);
    await expect(aba.getByText("Total")).toBeVisible();
  }

  await ganha.getByRole("button", { name: "Guardar as datas" }).click();
  await expect(ganha.getByText("Suas datas estão guardadas")).toBeVisible();
  await perde.getByRole("button", { name: "Guardar as datas" }).click();

  const aviso = perde.getByRole("alert");
  await expect(aviso).toHaveText("O Villetta não está livre nessas datas. Escolha outras.");
  await expect(aviso).toBeFocused();
  await expect(aviso).toBeInViewport();
  await expect(dia(perde, entrada)).toHaveAttribute("data-situacao", "ocupada");
  await expect(dia(perde, saida)).toHaveAttribute("data-situacao", "livre");
  await expect(perde.getByRole("button", { name: "Guardar as datas" })).toBeHidden();
});

// Com a API parada, o Caddy responde 502 sem corpo. Sem internet, não há resposta nenhuma.
const falhas: [string, (rota: Route) => Promise<void>][] = [
  ["a API está parada", (rota) => rota.fulfill({ status: 502 })],
  ["a internet caiu", (rota) => rota.abort()],
];

for (const [motivo, falhar] of falhas) {
  test(`quando ${motivo}, a tela explica e oferece o WhatsApp`, async ({ page }) => {
    await page.route("**/api/**", falhar);
    await page.goto("/");

    await expect(page.getByRole("alert")).toContainText("O sistema de reservas não respondeu");
    const enviar = page.getByRole("link", { name: "Enviar pelo WhatsApp" });
    await expect(enviar).toBeInViewport();
    const link = new URL((await enviar.getAttribute("href")) ?? "");
    expect(link.origin).toBe("https://wa.me");
    expect(link.searchParams.get("text")).toContain("quais datas estão livres no Maison");

    await page.unroute("**/api/**");
    await page.getByRole("button", { name: "Tentar de novo" }).click();
    await expect(page.getByRole("grid")).toBeVisible();
  });
}

test("se a API cai na hora do pedido, a mensagem leva as datas escolhidas", async ({
  page,
  request,
}) => {
  const { entrada, saida } = await noitesLivres(request, "piemont");
  await page.goto("/");
  await page.getByRole("radio", { name: "Piemont" }).check();
  await escolherDatas(page, entrada, saida);
  await page.route("**/api/v1/pedidos", (rota) => rota.fulfill({ status: 502 }));
  await page.getByRole("button", { name: "Guardar as datas" }).click();

  await expect(page.getByRole("alert")).toContainText("O sistema de reservas não respondeu");
  await expect(page.getByRole("blockquote")).toContainText("reservar o Piemont");
  await expect(page.getByRole("blockquote")).toContainText("(4 noites). As datas estão livres?");

  await page.getByRole("button", { name: "Tentar de novo" }).click();
  await expect(page.getByRole("button", { name: "Guardar as datas" })).toBeVisible();
});

test("o pedido só sai depois que o preço apareceu", async ({ page, request }) => {
  const { entrada, saida } = await noitesLivres(request, "maison");
  let pedidos = 0;
  await page.route("**/api/v1/pedidos", (rota) => {
    pedidos++;
    return rota.abort();
  });
  let mostrarPreco = () => {};
  const preco = new Promise<void>((resolver) => {
    mostrarPreco = resolver;
  });
  await page.route("**/api/v1/cotacao*", async (rota) => {
    await preco;
    await rota.continue();
  });
  await page.goto("/");
  await escolherDatas(page, entrada, saida);
  const nome = page.getByLabel("Seu nome, se quiser");
  await nome.press("Enter");
  expect(pedidos).toBe(0);

  mostrarPreco();
  await expect(page.getByText("Total")).toBeVisible();
  await nome.press("Enter");
  await expect(page.getByRole("alert")).toContainText("O sistema de reservas não respondeu");
  expect(pedidos).toBe(1);
});

test("um erro inesperado mostra uma frase, e não uma página em branco", async ({ page }) => {
  await page.route("**/api/v1/disponibilidade*", (rota) =>
    rota.fulfill({ json: { chale: "maison", agenda: true } }),
  );
  await page.goto("/");
  await expect(page.getByRole("alert")).toContainText("Recarregue a página");
});

test("um chalé sem agenda ligada avisa que a anfitriã confere as datas", async ({ page }) => {
  const json: Esquemas["AgendaDesligada"] = { chale: "piemont", agenda: false };
  await page.route("**/api/v1/disponibilidade?chale=piemont", (rota) => rota.fulfill({ json }));
  await page.goto("/");
  await expect(page.getByText("ainda não aparece aqui")).toBeHidden();
  await page.getByRole("radio", { name: "Piemont" }).check();

  await expect(page.getByText("A agenda do Piemont ainda não aparece aqui")).toBeVisible();
  await expect(page.getByRole("grid")).toBeVisible();
});

test("a estadia mínima devolve a escolha da saída, com o motivo", async ({ page, request }) => {
  const { entrada } = await noitesLivres(request, "piemont");
  const json: Esquemas["Erro"] = {
    erro: true,
    codigo: "estadia_minima",
    mensagem: "A estadia mínima é de 3 noites.",
  };
  await page.route("**/api/v1/cotacao*", (rota) => rota.fulfill({ status: 422, json }));
  await page.goto("/");
  await page.getByRole("radio", { name: "Piemont" }).check();
  await escolherDatas(page, entrada, somarDias(entrada, 1));

  await expect(page.getByRole("alert")).toHaveText(json.mensagem);
  await expect(page.getByRole("alert")).toBeInViewport();
  await expect(dia(page, entrada)).toHaveAttribute("data-papel", "entrada");

  await page.unroute("**/api/v1/cotacao*");
  await escolherSaida(somarDias(entrada, 3));
  await expect(page.getByText("São 3 noites")).toBeVisible();
  await expect(page.getByRole("alert")).toBeHidden();

  async function escolherSaida(saida: string) {
    if (!(await dia(page, saida).isVisible())) {
      await page.getByRole("button", { name: "Próximo mês" }).click();
    }
    await dia(page, saida).click();
  }
});

test("as datas escolhidas acompanham a troca de chalé e valem de novo na volta", async ({
  page,
  request,
}) => {
  const { entrada, saida } = await noitesLivres(request, "maison");
  const json: Esquemas["AgendaLigada"] = {
    chale: "villetta",
    agenda: true,
    atualizadoEm: new Date().toISOString(),
    ocupado: [[entrada, saida]],
  };
  await page.route("**/api/v1/disponibilidade?chale=villetta", (rota) => rota.fulfill({ json }));
  await page.goto("/");
  await escolherDatas(page, entrada, saida);
  await expect(page.getByText("Total")).toBeVisible();

  await page.getByRole("radio", { name: "Villetta" }).check();
  await expect(page.getByRole("alert")).toContainText("O Villetta não está livre nessas datas");
  await expect(page.getByText("Total")).toBeHidden();

  await page.getByRole("radio", { name: "Maison" }).check();
  await expect(page.getByText("São 4 noites")).toBeVisible();
  await expect(page.getByText("Total")).toBeVisible();
});

test("a contagem não promete mais do que os 30 minutos", async ({ page, request }) => {
  const { entrada, saida } = await noitesLivres(request, "maison");
  const criacao = Date.parse("2027-01-10T12:00:00-03:00");
  await page.route("**/api/v1/pedidos", (rota) =>
    rota.fulfill({
      status: 201,
      // O servidor renova este cabeçalho uma vez por segundo, então ele pode chegar atrasado.
      headers: { Date: new Date(criacao - 1_000).toUTCString() },
      json: pedidoCriado(criacao + MEIA_HORA),
    }),
  );
  await page.clock.install();
  await page.goto("/");
  await escolherDatas(page, entrada, saida);
  await expect(page.getByText("Total")).toBeVisible();
  await page.clock.pauseAt(new Date(Date.now() + 60_000));
  await page.getByRole("button", { name: "Guardar as datas" }).click();
  await expect(page.getByRole("timer")).toHaveText("faltam 30:00");
});

test("o pedido continua na tela ao recarregar, e o prazo termina sozinho", async ({ page }) => {
  await page.clock.install();
  const agora = Date.now();
  const criado = pedidoCriado(agora + MEIA_HORA);
  await page.addInitScript((pedido) => sessionStorage.setItem("pedido-1", JSON.stringify(pedido)), {
    ...criado,
    pessoas: 2,
    link: criado.whatsappBaseUrl,
    venceEm: agora + MEIA_HORA,
  });

  await page.goto("/");
  await expect(page.getByRole("timer")).toHaveText(/faltam (30:00|29:5\d)/);
  await page.clock.fastForward("29:30");
  await expect(page.getByRole("timer")).toHaveText(/faltam 0:[0-3]\d/);
  await page.clock.fastForward("00:31");

  await expect(page.getByRole("heading", { level: 1 })).toHaveText("O prazo terminou");
  await expect(page.getByText("ainda pode confirmar o seu pedido")).toBeVisible();
  await expect(page.getByRole("link", { name: "Enviar pelo WhatsApp" })).toBeVisible();
});
