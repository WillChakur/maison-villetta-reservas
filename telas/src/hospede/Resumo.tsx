import { type FormEvent, useEffect, useEffectEvent, useState } from "react";
import { Aviso } from "../Aviso.tsx";
import { type Chale, type Cotacao, cotar, criarPedido, type Resultado } from "../api.ts";
import type { Selecao } from "../calendario/selecao.ts";
import { contar, type Dia } from "../datas.ts";
import { reais } from "../dinheiro.ts";
import { ForaDoAr } from "./ForaDoAr.tsx";
import type { PedidoGuardado } from "./pedidoGuardado.ts";
import { assinar } from "./whatsapp.ts";

type Props = {
  chale: Chale;
  selecao: Selecao;
  aoReservar: (pedido: PedidoGuardado) => void;
  /** Outra pessoa ficou com as datas. */
  aoPerder: () => void;
  /** As datas estão livres, mas quebram uma regra, como a estadia mínima. */
  aoRecusar: (entrada: Dia, mensagem: string) => void;
  aoTentar: () => void;
};

export function Resumo({ chale, selecao, aoReservar, aoPerder, aoRecusar, aoTentar }: Props) {
  const [cotacao, setCotacao] = useState<Cotacao | "calculando" | "fora">("calculando");
  const [pessoas, setPessoas] = useState(2);
  const [nome, setNome] = useState("");
  const [enviando, setEnviando] = useState(false);
  const [recusa, setRecusa] = useState("");

  const receber = useEffectEvent((entrada: Dia, resposta: Resultado<Cotacao>) => {
    if (resposta.tipo === "fora") setCotacao("fora");
    else if (resposta.tipo === "recusa") aoRecusar(entrada, resposta.mensagem);
    else if (resposta.dados.disponivel) setCotacao(resposta.dados);
    else aoPerder();
  });

  useEffect(() => {
    if (selecao.fase !== "completa") return;
    let atual = true;
    setCotacao("calculando");
    setRecusa("");
    cotar(chale, selecao.entrada, selecao.saida).then((resposta) => {
      if (atual) receber(selecao.entrada, resposta);
    });
    return () => {
      atual = false;
    };
  }, [chale, selecao]);

  if (selecao.fase !== "completa") {
    return <p className="suave">Escolha a entrada e a saída para ver o preço.</p>;
  }
  if (cotacao === "fora") {
    return <ForaDoAr chale={chale} selecao={selecao} aoTentar={aoTentar} />;
  }

  const { entrada, saida } = selecao;
  const esperando = enviando || cotacao === "calculando";

  async function enviar(evento: FormEvent) {
    evento.preventDefault();
    if (esperando) return;
    setEnviando(true);
    setRecusa("");
    const resposta = await criarPedido({ chale, entrada, saida, pessoas });
    setEnviando(false);
    if (resposta.tipo === "fora") setCotacao("fora");
    else if (resposta.tipo === "certo") {
      const { dados, horaDoServidor } = resposta;
      aoReservar({
        ...dados,
        pessoas,
        link: assinar(dados.whatsappBaseUrl, nome),
        venceEm: Date.now() + Date.parse(dados.expiraEm) - horaDoServidor,
      });
    } else if (resposta.codigo === "datas_ocupadas") aoPerder();
    else setRecusa(resposta.mensagem);
  }

  return (
    <form onSubmit={enviar}>
      <div aria-live="polite">
        {cotacao === "calculando" ? (
          <p className="suave">Calculando o preço…</p>
        ) : (
          <Preco cotacao={cotacao} />
        )}
      </div>
      <fieldset className="opcoes">
        <legend>Quantas pessoas</legend>
        {[1, 2].map((quantas) => (
          <label key={quantas} className="opcao">
            <input
              type="radio"
              name="pessoas"
              checked={pessoas === quantas}
              onChange={() => setPessoas(quantas)}
            />
            {contar(quantas, "pessoa", "pessoas")}
          </label>
        ))}
      </fieldset>
      <label className="campo">
        Seu nome, se quiser
        <input
          autoComplete="name"
          maxLength={60}
          value={nome}
          onChange={(evento) => setNome(evento.target.value)}
          aria-describedby="sobre-o-nome"
        />
      </label>
      <p className="dica" id="sobre-o-nome">
        Fica no seu aparelho e só entra na mensagem do WhatsApp.
      </p>
      {recusa && <Aviso>{recusa}</Aviso>}
      <button type="submit" className="botao" aria-disabled={esperando}>
        {enviando ? "Guardando as datas…" : "Guardar as datas por 30 minutos"}
      </button>
      <p className="dica">
        Você não paga nada agora. A reserva vale depois que a anfitriã confirma o sinal.
      </p>
    </form>
  );
}

function Preco({ cotacao }: { cotacao: Cotacao }) {
  return (
    <dl className="preco">
      {cotacao.linhas.map((linha) => (
        <div key={`${linha.rotulo} ${linha.diaria}`}>
          <dt>
            {contar(linha.noites, "noite", "noites")} de {reais(linha.diaria)}
            <small>{linha.rotulo}</small>
          </dt>
          <dd>{reais(linha.subtotal)}</dd>
        </div>
      ))}
      {cotacao.desconto && (
        <div>
          <dt>
            {cotacao.desconto.nome}
            <small>{cotacao.desconto.rotulo}</small>
          </dt>
          <dd>{reais(-cotacao.desconto.valor)}</dd>
        </div>
      )}
      {cotacao.limpeza > 0 && (
        <div>
          <dt>Limpeza</dt>
          <dd>{reais(cotacao.limpeza)}</dd>
        </div>
      )}
      <div className="preco-total">
        <dt>Total</dt>
        <dd>{reais(cotacao.total)}</dd>
      </div>
      {cotacao.sinal !== null && (
        <div>
          <dt>Sinal para confirmar</dt>
          <dd>{reais(cotacao.sinal)}</dd>
        </div>
      )}
    </dl>
  );
}
