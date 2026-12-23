import type { Chale } from "./api.ts";
import { CHALES, TODOS_OS_CHALES } from "./chales.ts";

type Props = { chale: Chale; aoEscolher: (chale: Chale) => void };

export function EscolhaDoChale({ chale, aoEscolher }: Props) {
  return (
    <fieldset className="chales">
      <legend>Chalé</legend>
      {TODOS_OS_CHALES.map((opcao) => {
        const { nome, descricao, icone } = CHALES[opcao];
        return (
          <label key={opcao} className="chale">
            <input
              type="radio"
              name="chale"
              checked={opcao === chale}
              onChange={() => aoEscolher(opcao)}
            />
            <svg viewBox="0 0 24 24" aria-hidden="true">
              <path d={icone} />
            </svg>
            <strong>{nome}</strong>
            <span>{descricao}</span>
          </label>
        );
      })}
    </fieldset>
  );
}
