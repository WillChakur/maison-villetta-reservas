import { useEffect, useState } from "react";
import { CHALES } from "../chales.ts";
import { contar, diaCurto, hora } from "../datas.ts";
import { SENHA_DA_DEMONSTRACAO } from "../demonstracao.tsx";
import { reais } from "../dinheiro.ts";
import { Mensagem } from "./Mensagem.tsx";
import type { PedidoGuardado } from "./pedidoGuardado.ts";

type Props = { pedido: PedidoGuardado; aoRecomecar: () => void };

export function PedidoFeito({ pedido, aoRecomecar }: Props) {
  const segundos = useContagem(pedido.venceEm);
  const { cotacao } = pedido;
  const prazo = hora(pedido.expiraEm);

  return (
    <article className="pedido-feito">
      <h1 tabIndex={-1}>{segundos > 0 ? "Suas datas estão guardadas" : "O prazo terminou"}</h1>
      {segundos > 0 ? (
        <p className="prazo">
          Até {prazo}
          <span role="timer">faltam {minutosESegundos(segundos)}</span>
        </p>
      ) : (
        <p className="aviso" role="status">
          As datas ficaram guardadas até {prazo} e voltaram para a agenda. A anfitriã ainda pode
          confirmar o seu pedido se ninguém reservou antes.
        </p>
      )}

      <h2>Agora mande a mensagem</h2>
      <p>
        A anfitriã responde com a chave do Pix
        {cotacao.sinal !== null && ` para o sinal de ${reais(cotacao.sinal)}`} e confirma a reserva
        quando ele chega.
      </p>
      <Mensagem link={pedido.link} />
      {SENHA_DA_DEMONSTRACAO && (
        <a className="botao" href="/painel/">
          Ver o pedido no painel da anfitriã
        </a>
      )}

      <h2>Seu pedido</h2>
      <dl className="preco">
        <div>
          <dt>Código do pedido</dt>
          <dd className="codigo">{pedido.codigo}</dd>
        </div>
        <div>
          <dt>Chalé</dt>
          <dd>
            {CHALES[cotacao.chale].nome}, {contar(pedido.pessoas, "pessoa", "pessoas")}
          </dd>
        </div>
        <div>
          <dt>Entrada</dt>
          <dd>{diaCurto(cotacao.entrada)}, a partir das 14h</dd>
        </div>
        <div>
          <dt>Saída</dt>
          <dd>{diaCurto(cotacao.saida)}, até as 10h</dd>
        </div>
        <div className="preco-total">
          <dt>Total de {contar(cotacao.noites, "noite", "noites")}</dt>
          <dd>{reais(cotacao.total)}</dd>
        </div>
      </dl>

      <button type="button" className="botao botao-claro" onClick={aoRecomecar}>
        Fazer outro pedido
      </button>
      {segundos > 0 && (
        <p className="dica">As datas deste pedido continuam guardadas até {prazo}.</p>
      )}
    </article>
  );
}

function useContagem(venceEm: number): number {
  const [agora, setAgora] = useState(Date.now);
  useEffect(() => {
    const intervalo = setInterval(() => setAgora(Date.now()), 1000);
    return () => clearInterval(intervalo);
  }, []);
  return Math.max(0, Math.ceil((venceEm - agora) / 1000));
}

function minutosESegundos(segundos: number): string {
  return `${Math.floor(segundos / 60)}:${String(segundos % 60).padStart(2, "0")}`;
}
