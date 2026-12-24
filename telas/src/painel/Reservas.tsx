import { useEffect, useRef, useState } from "react";
import { Aviso } from "../Aviso.tsx";
import type { Chale, Resultado } from "../api.ts";
import { useAgenda } from "../calendario/agenda.ts";
import { CHALES } from "../chales.ts";
import type { Dia } from "../datas.ts";
import { anotarReserva, bloquear, cancelar, confirmar, type PedidoDaAnfitria } from "./api.ts";
import { GRUPOS, type Grupo, grupoDe } from "./grupos.ts";
import { type Marca, MarcarNoites } from "./MarcarNoites.tsx";
import { Pergunta } from "./Pergunta.tsx";
import { datasDe, Reserva } from "./Reserva.tsx";
import type { TelaAberta } from "./tela.ts";
import { cedoDemais } from "./toques.ts";
import { useRepetir } from "./useRepetir.ts";

/** A parte da tela em que a ação começou, e onde aparece o que aconteceu. */
type Lugar = Grupo | "calendario";

type Acao = {
  lugar: Lugar;
  /** O código do pedido, para o botão dele mostrar que está andando. */
  alvo: string;
  pedir: () => Promise<Resultado<PedidoDaAnfitria>>;
  feito: string;
  /** Quando a frase da API para datas ocupadas não serve. */
  ocupadas?: string;
};

const MARCAS = {
  reserva: { pedir: anotarReserva, feito: "Reserva anotada" },
  bloqueio: { pedir: bloquear, feito: "Datas bloqueadas" },
};

export function Reservas({ tela, ler }: { tela: TelaAberta; ler: () => Promise<void> }) {
  const { pedidos, mudouEm, semResposta } = tela;
  const [chale, setChale] = useState<Chale>("maison");
  const { agenda, recarregar } = useAgenda(chale);
  const [agindo, setAgindo] = useState("");
  const [recado, setRecado] = useState<{ lugar: Lugar; bom: boolean; texto: string } | null>(null);
  const [pergunta, setPergunta] = useState<PedidoDaAnfitria | null>(null);
  const mexeuEm = useRef(0);
  const titulo = useRef<HTMLHeadingElement>(null);

  const atualizar = () => Promise.all([ler(), recarregar()]);
  useRepetir(atualizar);

  useEffect(() => {
    // O botão de entrar saiu da tela junto com o foco.
    if (document.activeElement === document.body) titulo.current?.focus();
  }, []);

  /** Devolve se deu certo. */
  async function agir({ lugar, alvo, pedir, feito, ocupadas }: Acao): Promise<boolean> {
    if (agindo) return false;
    setAgindo(alvo);
    setRecado(null);
    const resposta = await pedir();
    // A lista vem sempre da API. Corrigir a cópia daqui daria duas versões do mesmo pedido.
    const leitura = atualizar();
    // Sem conexão, esperar a leitura só atrasaria o aviso.
    if (resposta.tipo !== "fora") await leitura;
    mexeuEm.current = performance.now();
    setAgindo("");
    if (resposta.tipo === "certo") setRecado({ lugar, bom: true, texto: feito });
    else if (resposta.tipo === "fora") {
      const texto = "O sistema não respondeu. Tente de novo. Repetir não causa problema.";
      setRecado({ lugar, bom: false, texto });
    } else {
      const texto = (resposta.codigo === "datas_ocupadas" && ocupadas) || resposta.mensagem;
      setRecado({ lugar, bom: false, texto });
    }
    return resposta.tipo === "certo";
  }

  function aoConfirmar({ codigo }: PedidoDaAnfitria) {
    if (cedoDemais(Math.max(mudouEm, mexeuEm.current))) return;
    agir({
      lugar: "esperando",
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
        lugar: grupo,
        alvo: pedido.codigo,
        pedir: () => cancelar(pedido.codigo),
        feito: GRUPOS[grupo].feito(pedido),
      });
    }
  }

  function aoMarcar(marca: Marca, entrada: Dia, saida: Dia) {
    const { pedir, feito } = MARCAS[marca];
    return agir({
      lugar: "calendario",
      alvo: marca,
      pedir: () => pedir({ chale, entrada, saida }),
      feito: `${feito} no ${CHALES[chale].nome}.`,
    });
  }

  const doGrupo = (grupo: Grupo) => pedidos.filter((pedido) => grupoDe(pedido) === grupo);
  const confirmadas = doGrupo("confirmadas");
  const bloqueios = doGrupo("bloqueios");
  // O mais recente primeiro. Quem já deixou o prazo passar fica embaixo sem outra regra.
  const esperando = doGrupo("esperando").sort(
    (a, b) => Date.parse(b.criadoEm) - Date.parse(a.criadoEm),
  );

  const recadoDe = (lugar: Lugar) =>
    recado?.lugar === lugar && <Aviso bom={recado.bom}>{recado.texto}</Aviso>;
  const cabecalho = (grupo: Grupo, quantos: number) => (
    <>
      <h2 id={grupo}>
        {GRUPOS[grupo].titulo} {quantos > 0 && <span className="quantos">{quantos}</span>}
      </h2>
      {recadoDe(grupo)}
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
          As do Airbnb e de outras agendas não aparecem aqui, só ocupam o calendário.
        </p>
        {cartoes(confirmadas)}
      </section>

      <section aria-labelledby="bloqueios">
        {cabecalho("bloqueios", bloqueios.length)}
        {bloqueios.length === 0 && <p className="suave">Nenhuma data bloqueada.</p>}
        {cartoes(bloqueios)}
      </section>

      <section aria-labelledby="calendario">
        <h2 id="calendario">Marcar no calendário</h2>
        {recadoDe("calendario")}
        <p className="suave">
          Anote aqui a reserva que você fechou pelo WhatsApp. Se o chalé vai ficar vazio, só
          bloqueie as datas.
        </p>
        <MarcarNoites
          chale={chale}
          aoTrocar={setChale}
          agenda={agenda}
          bloqueios={bloqueios}
          agindo={agindo}
          aoMarcar={aoMarcar}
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
