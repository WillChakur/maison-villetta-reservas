import createClient from "openapi-fetch";
import type { components, paths } from "./contrato";

export type Esquemas = components["schemas"];
export type Chale = Esquemas["Chale"];
export type Cotacao = Esquemas["CotacaoDaEstadia"];
export type NovoPedido = Esquemas["NovoPedido"];
export type PedidoCriado = Esquemas["PedidoCriado"];

/** A API atende, recusa e diz por quê, ou está fora do ar. */
export type Resultado<T> =
  | { tipo: "certo"; dados: T; horaDoServidor: number }
  | { tipo: "recusa"; codigo: string; mensagem: string }
  | { tipo: "fora" };

// Sem prazo, o navegador espera minutos por uma conexão que caiu.
const PRAZO = 10_000;

// O servidor renova o cabeçalho Date uma vez por segundo. Contar o atraso faz o prazo do hóspede
// terminar na tela junto com o do banco ou um segundo antes, nunca depois.
const ATRASO_DO_CABECALHO = 1_000;

export const api = createClient<paths>({
  baseUrl: "",
  fetch: (requisicao) => fetch(requisicao, { signal: AbortSignal.timeout(PRAZO) }),
});

type Resposta<T> = { data?: T; error?: unknown; response: Response };

export async function resultado<T>(chamada: Promise<Resposta<T>>): Promise<Resultado<T>> {
  let resposta: Resposta<T>;
  try {
    resposta = await chamada;
  } catch {
    return { tipo: "fora" };
  }
  const { data, error, response } = resposta;
  if (response.ok) {
    const cabecalho = Date.parse(response.headers.get("Date") ?? "") || Date.now();
    return { tipo: "certo", dados: data as T, horaDoServidor: cabecalho + ATRASO_DO_CABECALHO };
  }
  // Com a API parada, quem responde é o Caddy, com um 502 sem o corpo de erro.
  if (response.status < 500 && eErro(error)) {
    return { tipo: "recusa", codigo: error.codigo, mensagem: error.mensagem };
  }
  return { tipo: "fora" };
}

function eErro(corpo: unknown): corpo is Esquemas["Erro"] {
  return typeof corpo === "object" && corpo !== null && "codigo" in corpo && "mensagem" in corpo;
}

export const lerDisponibilidade = (chale: Chale) =>
  resultado(api.GET("/api/v1/disponibilidade", { params: { query: { chale } } }));

export const cotar = (chale: Chale, entrada: string, saida: string) =>
  resultado(api.GET("/api/v1/cotacao", { params: { query: { chale, entrada, saida } } }));

export const criarPedido = (body: NovoPedido) => resultado(api.POST("/api/v1/pedidos", { body }));
