/** Vazia no sistema da pousada. O endereço público com dados inventados é montado com ela. */
export const SENHA_DA_DEMONSTRACAO = import.meta.env.VITE_SENHA_DA_DEMONSTRACAO;

export function FaixaDaDemonstracao() {
  const noPainel = location.pathname.startsWith("/painel");
  return (
    <aside className="demonstracao">
      <p>
        <strong>Demonstração.</strong>{" "}
        {noPainel
          ? "Os pedidos são inventados e esperam o sinal até as 4h, quando tudo volta ao início."
          : "Nenhuma reserva feita aqui é de verdade, e tudo volta ao início às 4h."}
      </p>
      <a href={noPainel ? "/" : "/painel/"}>
        {noPainel ? "Ver a tela do hóspede" : "Ver o painel da anfitriã"}
      </a>
    </aside>
  );
}
