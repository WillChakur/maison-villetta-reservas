import { type FormEvent, useRef, useState } from "react";
import { Aviso } from "../Aviso.tsx";
import { contar, type Dia, diaCurto, diaDaSemana } from "../datas.ts";
import { lerReais, reais } from "../dinheiro.ts";
import type { CalendarioDePrecos } from "./api.ts";

type Props = {
  noites: Dia[];
  precos: CalendarioDePrecos;
  agindo: boolean;
  /** Responde se o preço ficou guardado. */
  aoGuardar: (preco: number, noFimDeSemana: number | null) => Promise<boolean>;
  aoVoltar: () => void;
};

const SEXTA = 5;

export function FormularioDePreco({ noites, precos, agindo, aoGuardar, aoVoltar }: Props) {
  const [preco, setPreco] = useState("");
  const [noFimDeSemana, setNoFimDeSemana] = useState("");
  const [recusa, setRecusa] = useState("");
  const campo = useRef<HTMLInputElement>(null);

  const deFimDeSemana = noites.filter((dia) => diaDaSemana(dia) >= SEXTA).length;
  const misturadas = deFimDeSemana > 0 && deFimDeSemana < noites.length;
  const uma = noites.length === 1 && noites[0];

  async function enviar(evento: FormEvent) {
    evento.preventDefault();
    if (agindo) return;
    setRecusa("");
    if (!preco) return campo.current?.focus();
    const valor = lerReais(preco);
    const outro = misturadas && noFimDeSemana ? lerReais(noFimDeSemana) : undefined;
    if (valor === null || outro === null) {
      return setRecusa("Não entendi o valor. Digite como no Airbnb, por exemplo 685 ou 1.888.");
    }
    if (await aoGuardar(valor, outro ?? null)) {
      // O que já foi digitado para a noite seguinte continua no campo.
      setPreco((atual) => atual.slice(preco.length));
      setNoFimDeSemana("");
    }
  }

  return (
    <form onSubmit={enviar}>
      <label className="campo">
        {uma ? "Preço no Airbnb" : "Preço de cada noite no Airbnb"}
        <input
          ref={campo}
          inputMode="decimal"
          autoComplete="off"
          enterKeyHint="done"
          value={preco}
          onChange={(evento) => setPreco(evento.target.value)}
          aria-describedby="preco-de-hoje"
        />
      </label>
      {misturadas && (
        <label className="campo">
          Sexta e sábado, se for outro
          <input
            inputMode="decimal"
            autoComplete="off"
            enterKeyHint="done"
            value={noFimDeSemana}
            onChange={(evento) => setNoFimDeSemana(evento.target.value)}
          />
        </label>
      )}
      <p className="dica" id="preco-de-hoje">
        {precoDeHoje(noites, precos)}
        {uma && " Depois de guardar, a tela passa para a noite seguinte."}
      </p>
      {recusa && <Aviso>{recusa}</Aviso>}
      <button type="submit" className="botao" aria-disabled={agindo}>
        {agindo
          ? "Guardando…"
          : `Guardar ${uma ? diaCurto(uma) : contar(noites.length, "noite", "noites")}`}
      </button>
      {noites.some((dia) => precos.noites[dia]?.daTabela === false) && (
        <button
          type="button"
          className="botao botao-claro"
          aria-disabled={agindo}
          onClick={aoVoltar}
        >
          Voltar ao preço da tabela
        </button>
      )}
    </form>
  );
}

function precoDeHoje(noites: Dia[], precos: CalendarioDePrecos): string {
  const valores = noites.map((dia) => precos.noites[dia]?.preco ?? 0);
  const [menor, maior] = [Math.min(...valores), Math.max(...valores)];
  return menor === maior
    ? `Hoje o site cobra ${reais(menor)}.`
    : `Hoje o site cobra de ${reais(menor)} a ${reais(maior)}.`;
}
