import { useCallback, useEffect, useRef, useState } from "react";
import { type Chale, lerDisponibilidade } from "../api.ts";
import { hoje, somarDias } from "../datas.ts";
import type { Janela, Periodo } from "./selecao.ts";

/** O mesmo DIAS_DE_AGENDA da API, que recusa datas depois disso. */
const DIAS_DE_AGENDA = 366;

export type Agenda =
  | { estado: "carregando" }
  | { estado: "fora" }
  | { estado: "pronta"; ligada: boolean; ocupado: readonly Periodo[] };

const CARREGANDO: Agenda = { estado: "carregando" };

export function useAgenda(chale: Chale): { agenda: Agenda; recarregar: () => Promise<void> } {
  // Uma agenda por chalé: a resposta que chega depois da troca não cai no chalé errado.
  const [agendas, setAgendas] = useState<Partial<Record<Chale, Agenda>>>({});
  const ultimaLeitura = useRef(0);

  const recarregar = useCallback(async () => {
    const guardar = (mudar: (atual: Agenda) => Agenda) =>
      setAgendas((outras) => ({ ...outras, [chale]: mudar(outras[chale] ?? CARREGANDO) }));

    guardar((atual) => (atual.estado === "fora" ? CARREGANDO : atual));
    const esta = ++ultimaLeitura.current;
    const nova = await lerAgenda(chale);
    // Uma resposta lenta pode ser de antes da última ação. Só a leitura mais nova vale.
    if (esta === ultimaLeitura.current) guardar(() => nova);
  }, [chale]);

  useEffect(() => {
    recarregar();
  }, [recarregar]);

  return { agenda: agendas[chale] ?? CARREGANDO, recarregar };
}

async function lerAgenda(chale: Chale): Promise<Agenda> {
  const resposta = await lerDisponibilidade(chale);
  if (resposta.tipo !== "certo") return { estado: "fora" };
  const { dados } = resposta;
  if (!dados.agenda) return { estado: "pronta", ligada: false, ocupado: [] };
  // O contrato diz [string, string], mas os tipos do openapi-fetch trocam o par por string[].
  return { estado: "pronta", ligada: true, ocupado: dados.ocupado as [string, string][] };
}

export function janelaDe(ocupado: readonly Periodo[]): Janela {
  const inicio = hoje();
  return { hoje: inicio, fim: somarDias(inicio, DIAS_DE_AGENDA), ocupado };
}
