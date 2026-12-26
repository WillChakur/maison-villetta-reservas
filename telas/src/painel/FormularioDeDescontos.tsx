import type { FormEvent } from "react";
import type { Descontos } from "./api.ts";

type Props = {
  descontos: Descontos;
  agindo: boolean;
  aoGuardar: (descontos: Descontos) => void;
};

const CAMPOS: { nome: keyof Descontos; rotulo: string; menor: number; maior: number }[] = [
  { nome: "semana", rotulo: "Desconto semanal, em 7 noites ou mais (%)", menor: 0, maior: 99 },
  { nome: "ultimaHora", rotulo: "Desconto de última hora (%)", menor: 0, maior: 99 },
  {
    nome: "diasDaUltimaHora",
    rotulo: "O de última hora vale até quantos dias antes",
    menor: 1,
    maior: 365,
  },
];

export function FormularioDeDescontos({ descontos, agindo, aoGuardar }: Props) {
  function enviar(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault();
    if (agindo) return;
    const campos = new FormData(evento.currentTarget);
    const numero = (nome: keyof Descontos) => Number(campos.get(nome));
    aoGuardar({
      semana: numero("semana"),
      ultimaHora: numero("ultimaHora"),
      diasDaUltimaHora: numero("diasDaUltimaHora"),
    });
  }

  return (
    <details className="descontos">
      <summary>Mudar os descontos</summary>
      <form onSubmit={enviar}>
        {CAMPOS.map(({ nome, rotulo, menor, maior }) => (
          <label key={nome} className="campo">
            {rotulo}
            <input
              type="number"
              name={nome}
              min={menor}
              max={maior}
              required
              defaultValue={descontos[nome]}
            />
          </label>
        ))}
        <p className="dica">Copie os do anúncio no Airbnb. Zero é sem desconto.</p>
        <button type="submit" className="botao" aria-disabled={agindo}>
          {agindo ? "Guardando…" : "Guardar os descontos"}
        </button>
      </form>
    </details>
  );
}
