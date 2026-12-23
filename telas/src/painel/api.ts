import { api, type Esquemas, resultado } from "../api.ts";

export type PedidoDaAnfitria = Esquemas["PedidoDaAnfitria"];

export const entrar = (senha: string) =>
  resultado(api.POST("/api/v1/admin/sessao", { body: { senha } }));

export const sair = () => resultado(api.DELETE("/api/v1/admin/sessao"));

export const listarPedidos = () => resultado(api.GET("/api/v1/admin/pedidos"));

export const bloquear = (body: Esquemas["NovoBloqueio"]) =>
  resultado(api.POST("/api/v1/admin/bloqueios", { body }));

export const confirmar = (codigo: string) =>
  resultado(api.POST("/api/v1/admin/pedidos/{codigo}/confirmar", { params: { path: { codigo } } }));

export const cancelar = (codigo: string) =>
  resultado(api.POST("/api/v1/admin/pedidos/{codigo}/cancelar", { params: { path: { codigo } } }));
