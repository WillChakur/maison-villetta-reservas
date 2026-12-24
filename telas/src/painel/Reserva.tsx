import { CHALES } from "../chales.ts";
import { contar, contarNoites, diaCurto, hora, quando } from "../datas.ts";
import { reais } from "../dinheiro.ts";
import type { PedidoDaAnfitria } from "./api.ts";
import { GRUPOS, grupoDe } from "./grupos.ts";

type Props = {
  pedido: PedidoDaAnfitria;
  /** O código em que a anfitriã acabou de tocar, enquanto a API não responde. */
  agindo: string;
  aoConfirmar: (pedido: PedidoDaAnfitria) => void;
  aoDesfazer: (pedido: PedidoDaAnfitria) => void;
};

/** O dia da saída continua livre. Em um bloqueio isso não é óbvio, então a frase diz que reabre. */
export const datasDe = ({ origem, entrada, saida }: PedidoDaAnfitria) =>
  origem === "bloqueio"
    ? `fecha ${diaCurto(entrada)}, e reabre ${diaCurto(saida)}`
    : `${diaCurto(entrada)}, a ${diaCurto(saida)}`;

/** Um pedido, uma reserva ou um bloqueio. Só o que o hóspede pediu tem pessoas e valores. */
export function Reserva({ pedido, agindo, aoConfirmar, aoDesfazer }: Props) {
  const { codigo, chale, entrada, saida, pessoas, total, sinal, criadoEm, expiraEm } = pedido;
  const grupo = grupoDe(pedido);
  const { nome } = CHALES[chale];
  return (
    <li className="reserva">
      <h3>
        {nome} {grupo !== "bloqueios" && <span className="codigo">{codigo}</span>}
      </h3>
      <p className="datas">{datasDe(pedido)}</p>
      <p className="suave">
        {contar(contarNoites(entrada, saida), "noite", "noites")}
        {pessoas !== null && ` para ${contar(pessoas, "pessoa", "pessoas")}`}
      </p>
      {total !== null && (
        <p>
          {sinal !== null && (
            <>
              Sinal de <strong>{reais(sinal)}</strong> em{" "}
            </>
          )}
          {reais(total)}
        </p>
      )}
      {grupo === "esperando" && (
        <p className={expiraEm ? "prazo-do-pedido" : "prazo-do-pedido prazo-vencido"}>
          {expiraEm
            ? `Datas guardadas até ${hora(expiraEm)}`
            : `O prazo terminou. Pedido feito ${quando(criadoEm)}`}
        </p>
      )}
      <div className="acoes">
        {grupo === "esperando" && (
          <button
            type="button"
            className="botao"
            aria-disabled={agindo !== ""}
            onClick={() => aoConfirmar(pedido)}
          >
            {agindo === codigo ? "Aguarde…" : "Confirmar"}
            <span className="so-leitor"> {codigo}</span>
          </button>
        )}
        <button
          type="button"
          className="botao botao-claro"
          aria-disabled={agindo !== ""}
          onClick={() => aoDesfazer(pedido)}
        >
          {GRUPOS[grupo].desfazer}
          <span className="so-leitor">
            {" "}
            {grupo === "bloqueios" ? `${nome}, ${datasDe(pedido)}` : codigo}
          </span>
        </button>
      </div>
    </li>
  );
}
