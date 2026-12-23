import { useRef, useState } from "react";
import { flushSync } from "react-dom";
import { Escolha } from "./Escolha.tsx";
import { PedidoFeito } from "./PedidoFeito.tsx";
import { guardarPedido, type PedidoGuardado, recuperarPedido } from "./pedidoGuardado.ts";

export function Hospede() {
  const [pedido, setPedido] = useState(recuperarPedido);
  const principal = useRef<HTMLElement>(null);

  function trocar(novo: PedidoGuardado | null) {
    guardarPedido(novo);
    flushSync(() => setPedido(novo));
    // A tela mudou inteira. Quem usa teclado ou leitor de tela recomeça do título.
    principal.current?.querySelector("h1")?.focus();
  }

  return (
    <>
      <header className="topo">
        <p className="marca">Maison &amp; Villetta</p>
        <p>Chalés em Monte Verde, MG</p>
      </header>
      <main ref={principal}>
        {pedido ? (
          <PedidoFeito pedido={pedido} aoRecomecar={() => trocar(null)} />
        ) : (
          <Escolha aoReservar={trocar} />
        )}
      </main>
    </>
  );
}
