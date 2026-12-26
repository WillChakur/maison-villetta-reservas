import { api, type Chale, type Esquemas, resultado } from "../api.ts";

export type PedidoDaAnfitria = Esquemas["PedidoDaAnfitria"];
export type CalendarioDePrecos = Esquemas["CalendarioDePrecos"];
export type Descontos = Esquemas["DescontosDoAnuncio"];

export const entrar = (senha: string) =>
  resultado(api.POST("/api/v1/admin/sessao", { body: { senha } }));

export const sair = () => resultado(api.DELETE("/api/v1/admin/sessao"));

export const listarPedidos = () => resultado(api.GET("/api/v1/admin/pedidos"));

export const anotarReserva = (body: Esquemas["NoitesDoChale"]) =>
  resultado(api.POST("/api/v1/admin/reservas", { body }));

export const bloquear = (body: Esquemas["NoitesDoChale"]) =>
  resultado(api.POST("/api/v1/admin/bloqueios", { body }));

export const confirmar = (codigo: string) =>
  resultado(api.POST("/api/v1/admin/pedidos/{codigo}/confirmar", { params: { path: { codigo } } }));

export const cancelar = (codigo: string) =>
  resultado(api.POST("/api/v1/admin/pedidos/{codigo}/cancelar", { params: { path: { codigo } } }));

export const lerPrecos = (chale: Chale) =>
  resultado(api.GET("/api/v1/admin/precos/{chale}", { params: { path: { chale } } }));

export const mudarPrecos = (chale: Chale, body: Esquemas["PrecoDasNoites"]) =>
  resultado(api.PUT("/api/v1/admin/precos/{chale}/noites", { params: { path: { chale } }, body }));

export const voltarATabela = (chale: Chale, entrada: string, saida: string) =>
  resultado(
    api.DELETE("/api/v1/admin/precos/{chale}/noites", {
      params: { path: { chale }, query: { entrada, saida } },
    }),
  );

export const mudarDescontos = (chale: Chale, body: Descontos) =>
  resultado(
    api.PUT("/api/v1/admin/precos/{chale}/descontos", { params: { path: { chale } }, body }),
  );
