import { useEffect, useEffectEvent, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { Aviso } from "../Aviso.tsx";
import type { Chale, Resultado } from "../api.ts";
import { Calendario, type Nota } from "../calendario/Calendario.tsx";
import { NADA, type Selecao } from "../calendario/selecao.ts";
import { CHALES } from "../chales.ts";
import { contar, contarNoites, type Dia, diaCurto, inicioDoMes, somarDias } from "../datas.ts";
import { reais, semCentavos } from "../dinheiro.ts";
import {
  type CalendarioDePrecos,
  type Descontos,
  lerPrecos,
  mudarDescontos,
  mudarPrecos,
  voltarATabela,
} from "./api.ts";
import { FormularioDeDescontos } from "./FormularioDeDescontos.tsx";
import { FormularioDePreco } from "./FormularioDePreco.tsx";
import { OpcoesDeChale } from "./OpcoesDeChale.tsx";
import { useRepetir } from "./useRepetir.ts";

/** A primeira e a última noite escolhidas. Depois de um toque só, o próximo pode ir até outra. */
type Escolha = { primeira: Dia; ultima: Dia; podeEsticar: boolean };

type Lugar = "noites" | "descontos";
type Recado = { lugar: Lugar; bom: boolean; texto: string };

export function Precos({ aoPerderASessao }: { aoPerderASessao: () => void }) {
  const [chale, setChale] = useState<Chale>("maison");
  // Um calendário por chalé: a resposta que chega depois da troca não cai no chalé errado.
  const [calendarios, setCalendarios] = useState<Partial<Record<Chale, CalendarioDePrecos>>>({});
  const [semResposta, setSemResposta] = useState(false);
  const [escolha, setEscolha] = useState<Escolha | null>(null);
  const [agindo, setAgindo] = useState(false);
  const [recado, setRecado] = useState<Recado | null>(null);
  const ultimaChamada = useRef(0);
  const formulario = useRef<HTMLDivElement>(null);

  const { nome } = CHALES[chale];
  const precos = calendarios[chale];

  async function chamar(pedido: Promise<Resultado<CalendarioDePrecos>>) {
    const esta = ++ultimaChamada.current;
    const resposta = await pedido;
    if (resposta.tipo === "recusa" && resposta.codigo === "sem_sessao") aoPerderASessao();
    // Uma resposta lenta pode ser de antes da última mudança. Só a chamada mais nova vale.
    if (esta === ultimaChamada.current) {
      setSemResposta(resposta.tipo === "fora");
      if (resposta.tipo === "certo") {
        setCalendarios((outros) => ({ ...outros, [chale]: resposta.dados }));
      }
    }
    return resposta;
  }

  const ler = () => {
    if (!agindo) chamar(lerPrecos(chale));
  };
  useRepetir(ler);
  const abrir = useEffectEvent((qual: Chale) => chamar(lerPrecos(qual)));
  useEffect(() => {
    abrir(chale);
  }, [chale]);

  /** Devolve se deu certo. */
  async function mudar(
    lugar: Lugar,
    pedir: () => Promise<Resultado<CalendarioDePrecos>>,
    feito: string,
  ): Promise<boolean> {
    if (agindo) return false;
    setAgindo(true);
    const resposta = await chamar(pedir());
    setAgindo(false);
    if (resposta.tipo === "certo") {
      setRecado({ lugar, bom: true, texto: `${feito}. O site mostra em até um minuto.` });
    } else {
      const texto =
        resposta.tipo === "recusa"
          ? resposta.mensagem
          : "O sistema não respondeu. Tente de novo. Repetir não causa problema.";
      setRecado({ lugar, bom: false, texto });
    }
    return resposta.tipo === "certo";
  }

  async function guardar(noites: Escolha, preco: number, noFimDeSemana: number | null) {
    const datas = { entrada: noites.primeira, saida: somarDias(noites.ultima, 1) };
    const outro = noFimDeSemana ? `, sexta e sábado por ${reais(noFimDeSemana)}` : "";
    const certo = await mudar(
      "noites",
      () => mudarPrecos(chale, { ...datas, preco, noFimDeSemana }),
      `Guardado no ${nome}: ${nomeDas(noites)} por ${reais(preco)}${outro}`,
    );
    if (certo) setEscolha((atual) => (atual === noites ? seguinteDe(noites) : atual));
    return certo;
  }

  async function voltar(noites: Escolha) {
    const certo = await mudar(
      "noites",
      () => voltarATabela(chale, noites.primeira, somarDias(noites.ultima, 1)),
      `De volta à tabela no ${nome}: ${nomeDas(noites)}`,
    );
    if (certo) setEscolha((atual) => (atual === noites ? null : atual));
  }

  const guardarDescontos = (descontos: Descontos) =>
    mudar("descontos", () => mudarDescontos(chale, descontos), `Descontos do ${nome} guardados`);

  const recadoDe = (lugar: Lugar) =>
    recado?.lugar === lugar && (
      <Aviso key={recado.texto} bom={recado.bom}>
        {recado.texto}
      </Aviso>
    );
  const dias = Object.keys(precos?.noites ?? {});
  const [hoje, fim] = [dias.at(0), dias.at(-1)];

  return (
    <div className="painel">
      <h1>Preços do site</h1>
      <p className="suave">
        Compare este calendário com o do Airbnb, mês a mês. Se um valor mudou, toque na noite e
        digite o que aparece lá, sem descontar nada.
      </p>
      <OpcoesDeChale
        chale={chale}
        aoTrocar={(novo) => {
          setChale(novo);
          setRecado(null);
        }}
      />
      {semResposta && (
        <Aviso>
          {precos
            ? "O sistema não está respondendo. Os preços podem ter mudado."
            : `Os preços do ${nome} não chegaram. O painel tenta de novo sozinho.`}
        </Aviso>
      )}
      {!precos && !semResposta && <p role="status">Carregando os preços do {nome}…</p>}

      {precos && hoje && fim && (
        <>
          <section className="precos" aria-labelledby="cada-noite">
            <h2 id="cada-noite">Cada noite no {nome}</h2>
            <p className="instrucao" role="status">
              {instrucao(escolha)}
            </p>
            <Calendario
              key={chale}
              primeiro={hoje}
              ultimo={fim}
              selecao={comoSelecao(escolha)}
              situacao={(dia) => (precos.noites[dia] ? "livre" : "fora")}
              nota={(dia) => notaDoPreco(precos.noites[dia])}
              aoEscolher={(dia) => {
                flushSync(() => {
                  setEscolha(escolher(dia, escolha));
                  setRecado(null);
                });
                formulario.current?.scrollIntoView({ block: "nearest" });
              }}
            />
            <ul className="legenda legenda-de-precos">
              <li>
                <small data-tipo="copiado">570</small> Copiado do Airbnb
              </li>
              <li>
                <small data-tipo="tabela">450</small> Da tabela do site, como nos meses fechados lá
              </li>
            </ul>
            {escolha && (
              <div ref={formulario}>
                <FormularioDePreco
                  noites={noitesDe(escolha)}
                  precos={precos}
                  agindo={agindo}
                  aoGuardar={(preco, noFimDeSemana) => guardar(escolha, preco, noFimDeSemana)}
                  aoVoltar={() => voltar(escolha)}
                />
              </div>
            )}
            {recadoDe("noites")}
          </section>

          <section aria-labelledby="descontos">
            <h2 id="descontos">Descontos do anúncio do {nome}</h2>
            <p>{fraseDos(precos.descontos)}</p>
            <FormularioDeDescontos
              // Fecha e volta aos valores guardados quando eles mudam.
              key={`${chale} ${JSON.stringify(precos.descontos)}`}
              descontos={precos.descontos}
              agindo={agindo}
              aoGuardar={guardarDescontos}
            />
            {recadoDe("descontos")}
          </section>
        </>
      )}
    </div>
  );
}

/** Um toque escolhe a noite. O seguinte, em uma noite mais à frente, escolhe todas até lá. */
function escolher(dia: Dia, atual: Escolha | null): Escolha | null {
  if (atual?.podeEsticar && dia === atual.primeira) return null;
  if (atual?.podeEsticar && dia > atual.primeira) {
    return { primeira: atual.primeira, ultima: dia, podeEsticar: false };
  }
  return { primeira: dia, ultima: dia, podeEsticar: true };
}

/** Depois de uma noite só, a próxima do mês, para copiar em sequência sem tocar no calendário. */
function seguinteDe({ primeira, ultima }: Escolha): Escolha | null {
  const seguinte = somarDias(ultima, 1);
  if (primeira !== ultima || inicioDoMes(seguinte) !== inicioDoMes(ultima)) return null;
  return { primeira: seguinte, ultima: seguinte, podeEsticar: false };
}

const noitesDe = ({ primeira, ultima }: Escolha): Dia[] =>
  Array.from({ length: contarNoites(primeira, ultima) + 1 }, (_, n) => somarDias(primeira, n));

/** O calendário pinta as duas pontas. Aqui a segunda é a última noite, e não o dia da saída. */
function comoSelecao(escolha: Escolha | null): Selecao {
  if (!escolha) return NADA;
  const { primeira, ultima } = escolha;
  return primeira === ultima
    ? { fase: "entrada", entrada: primeira }
    : { fase: "completa", entrada: primeira, saida: ultima };
}

function notaDoPreco(noite: CalendarioDePrecos["noites"][string] | undefined): Nota | undefined {
  if (!noite) return undefined;
  const origem = noite.daTabela ? "da tabela do site" : "copiado do Airbnb";
  return {
    texto: semCentavos(noite.preco),
    leitura: `, ${reais(noite.preco)}, ${origem}`,
    tipo: noite.daTabela ? "tabela" : "copiado",
  };
}

const nomeDas = ({ primeira, ultima }: Escolha) =>
  primeira === ultima ? diaCurto(primeira) : `de ${diaCurto(primeira)} a ${diaCurto(ultima)}`;

function instrucao(escolha: Escolha | null): string {
  if (!escolha) {
    return "Toque na noite que mudou. Para mudar várias, toque na primeira e na última.";
  }
  const quantas = noitesDe(escolha).length;
  return `${contar(quantas, "noite", "noites")}, ${nomeDas(escolha)}.`;
}

function fraseDos({ semana, ultimaHora, diasDaUltimaHora }: Descontos): string {
  const daSemana = semana ? `${semana}% em 7 noites ou mais` : "Sem desconto por semana";
  const deUltimaHora = ultimaHora
    ? `${ultimaHora}% nas noites dos próximos ${diasDaUltimaHora} dias`
    : "sem desconto de última hora";
  return `${daSemana} e ${deUltimaHora}. O site faz essa conta sozinho.`;
}
