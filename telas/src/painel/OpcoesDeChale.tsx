import type { Chale } from "../api.ts";
import { CHALES, TODOS_OS_CHALES } from "../chales.ts";

type Props = { chale: Chale; aoTrocar: (chale: Chale) => void };

export function OpcoesDeChale({ chale, aoTrocar }: Props) {
  return (
    <fieldset className="opcoes">
      <legend>Chalé</legend>
      {TODOS_OS_CHALES.map((opcao) => (
        <label key={opcao} className="opcao">
          <input
            type="radio"
            name="chale"
            checked={opcao === chale}
            onChange={() => aoTrocar(opcao)}
          />
          {CHALES[opcao].nome}
        </label>
      ))}
    </fieldset>
  );
}
