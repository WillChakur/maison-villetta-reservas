import { useEffect, useRef, useState } from "react";
import { Aviso } from "../Aviso.tsx";
import type { Chale, Resultado } from "../api.ts";
import { useAgenda } from "../calendario/agenda.ts";
import { CHALES } from "../chales.ts";
import type { Dia } from "../datas.ts";
import { bloquear, cancelar, confirmar, type PedidoDaAnfitria } from "./api.ts";
import { BLOQUEIO_NOVO, BloquearDatas } from "./BloquearDatas.tsx";
import { GRUPOS, type Grupo, grupoDe } from "./grupos.ts";
import { Pergunta } from "./Pergunta.tsx";
import { datasDe, Reserva } from "./Reserva.tsx";
import type { TelaAberta } from "./tela.ts";
import { cedoDemais } from "./toques.ts";
import { useRepetir } from "./useRepetir.ts";

type Acao = {
  grupo: Grupo;
  /** O código do pedido, para o botão dele mostrar que está andando. */
  alvo: string;
  pedir: () => Promise<Resultado<PedidoDaAnfitria>>;
  feito: string;
  /** Quando a frase da API para datas ocupadas não serve. */
  ocupadas?: string;
};

export function Reservas({ tela, ler }: { tela: TelaAberta; ler: () => Promise<void> }) {
  const { pedidos, mudouEm, semResposta } = tela;
  const [chale, setChale] = useState<Chale>("maison");
  const { agenda, recarregar } = useAgenda(chale);
  const [agindo, setAgindo] = useState("");
  const [recado, setRecado] = useState<{ grupo: Grupo; bom: boolean; texto: string } | null>(null);
  const [pergunta, setPergunta] = useState<PedidoDaAnfitria | null>(null);
  const mexeuEm = useRef(0);
  const titulo = useRef<HTMLHeadingElement>(null);

  const atualizar = () => Promise.all([ler(), recarregar()]);
  useRepetir(atualizar);

  useEffect(() => {
    // O botão de entrar saiu da tela junto com o foco.
    if (document.activeElement === document.body) titulo.current?.focus();
  }, []);

  async function agir({ grupo, alvo, pedir, feito, ocupadas }: Acao) {
    if (agindo) return;
    setAgindo(alvo);
    setRecado(null);
    const resposta = await pedir();
    // A lista vem sempre da API. Corrigir a cópia daqui daria duas versões do mesmo pedido.
    const leitura = atualizar();
    // Sem conexão, esperar a leitura só atrasaria o aviso.
    if (resposta.tipo !== "fora") await leitura;
    mexeuEm.current = performance.now();
    setAgindo("");
    if (resposta.tipo === "certo") setRecado({ grupo, bom: true, texto: feito });
    else if (resposta.tipo === "fora") {
      const texto = "O sistema não respondeu. Tente de novo. Repetir não causa problema.";
      setRecado({ grupo, bom: false, texto });
    } else {
      const texto = (resposta.codigo === "datas_ocupadas" && ocupadas) || resposta.mensagem;
      setRecado({ grupo, bom: false, texto });
    }
  }

  function aoConfirmar({ codigo }: PedidoDaAnfitria) {
    if (cedoDemais(Math.max(mudouEm, mexeuEm.current))) return;
    agir({
      grupo: "esperando",
      alvo: codigo,
      pedir: () => confirmar(codigo),
      feito: `Reserva ${codigo} confirmada.`,
      ocupadas: `As datas do pedido ${codigo} já têm outra reserva. Combine outras com o hóspede e cancele este pedido.`,
    });
  }

  function aoResponder(pedido: PedidoDaAnfitria, sim: boolean) {
    const grupo = grupoDe(pedido);
    setPergunta(null);
    mexeuEm.current = performance.now();
    if (sim) {
      agir({
        grupo,
        alvo: pedido.codigo,
        pedir: () => cancelar(pedido.codigo),
        feito: GRUPOS[grupo].feito(pedido),
      });
    }
  }

  function aoBloquear(entrada: Dia, saida: Dia) {
    agir({
      grupo: "bloqueios",
      alvo: BLOQUEIO_NOVO,
      pedir: () => bloquear({ chale, entrada, saida }),
      feito: `Datas bloqueadas no ${CHALES[chale].nome}.`,
    });
  }

  const doGrupo = (grupo: Grupo) => pedidos.filter((pedido) => grupoDe(pedido) === grupo);
  const confirmadas = doGrupo("confirmadas");
  const bloqueios = doGrupo("bloqueios");
  // O mais recente primeiro. Quem já deixou o prazo passar fica embaixo sem outra regra.
  const esperando = doGrupo("esperando").sort(
    (a, b) => Date.parse(b.criadoEm) - Date.parse(a.criadoEm),
  );

  const cabecalho = (grupo: Grupo, quantos: number) => (
    <>
      <h2 id={grupo}>
        {GRUPOS[grupo].titulo} {quantos > 0 && <span className="quantos">{quantos}</span>}
      </h2>
      {recado?.grupo === grupo && <Aviso bom={recado.bom}>{recado.texto}</Aviso>}
    </>
  );
  const cartoes = (lista: PedidoDaAnfitria[]) => (
    <ul className="reservas">
      {lista.map((pedido) => (
        <Reserva
          key={pedido.codigo}
          pedido={pedido}
          agindo={agindo}
          aoConfirmar={aoConfirmar}
          aoDesfazer={setPergunta}
        />
      ))}
    </ul>
  );

  return (
    <div className="painel">
      <h1 tabIndex={-1} ref={titulo}>
        Pedidos e reservas
      </h1>
      {semResposta && (
        <p className="aviso" role="status">
          O sistema não está respondendo. A lista pode ter mudado.
        </p>
      )}

      <section aria-labelledby="esperando">
        {cabecalho("esperando", esperando.length)}
        <p className="suave">
          {esperando.length === 0
            ? "Nenhum pedido esperando."
            : "Confirme quando o sinal chegar. Um pedido fora do prazo ainda pode ser confirmado, se ninguém reservou as datas antes."}
        </p>
        {cartoes(esperando)}
      </section>

      <section aria-labelledby="confirmadas">
        {cabecalho("confirmadas", confirmadas.length)}
        <p className="suave">
          {confirmadas.length === 0 && "Nenhuma reserva direta por enquanto. "}
          As do Airbnb, do Booking e do Google não aparecem aqui, só ocupam o calendário.
        </p>
        {cartoes(confirmadas)}
      </section>

      <section aria-labelledby="bloqueios">
        {cabecalho("bloqueios", bloqueios.length)}
        {cartoes(bloqueios)}
        <BloquearDatas
          chale={chale}
          aoTrocar={setChale}
          agenda={agenda}
          bloqueios={bloqueios}
          agindo={agindo}
          aoBloquear={aoBloquear}
          aoLiberar={setPergunta}
        />
      </section>

      {pergunta && (
        <Pergunta
          titulo={GRUPOS[grupoDe(pergunta)].pergunta(pergunta)}
          sim={GRUPOS[grupoDe(pergunta)].sim}
          aoResponder={(sim) => aoResponder(pergunta, sim)}
        >
          <p>
            <strong>{CHALES[pergunta.chale].nome}</strong>, {datasDe(pergunta)}.
          </p>
          <p>{GRUPOS[grupoDe(pergunta)].consequencia}</p>
        </Pergunta>
      )}
    </div>
  );
}
