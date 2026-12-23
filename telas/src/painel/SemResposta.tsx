import { Aviso } from "../Aviso.tsx";
import { useRepetir } from "./useRepetir.ts";

type Props = { ler: () => void; aoTentar: () => void };

export function SemResposta({ ler, aoTentar }: Props) {
  useRepetir(ler);
  return (
    <div className="entrada">
      <h1>Painel da anfitriã</h1>
      <Aviso>O sistema de reservas não respondeu. O painel tenta de novo sozinho.</Aviso>
      <button type="button" className="botao" onClick={aoTentar}>
        Tentar agora
      </button>
    </div>
  );
}
