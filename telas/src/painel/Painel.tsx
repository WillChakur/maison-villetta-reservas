import { useEffect, useEffectEvent, useRef, useState, useSyncExternalStore } from "react";
import { listarPedidos, sair } from "./api.ts";
import { Login } from "./Login.tsx";
import { Precos } from "./Precos.tsx";
import { Reservas } from "./Reservas.tsx";
import { SemResposta } from "./SemResposta.tsx";
import { depoisDeLer, type Tela } from "./tela.ts";

const PARTES = { "#reservas": "Reservas", "#precos": "Preços" };

export function Painel() {
  const [tela, setTela] = useState<Tela>({ nome: "abrindo" });
  const parte = useParte();
  const ultimaLeitura = useRef(0);

  async function ler() {
    const esta = ++ultimaLeitura.current;
    const lista = await listarPedidos();
    // Uma resposta lenta pode ser de antes da última ação. Só a leitura mais nova vale.
    if (esta !== ultimaLeitura.current) return;
    const agora = performance.now();
    setTela((atual) => depoisDeLer(atual, lista, agora));
  }

  const abrir = useEffectEvent(ler);
  useEffect(() => {
    abrir();
  }, []);

  async function encerrar() {
    await sair();
    // Recarregar também tira da memória da página os pedidos que estavam na tela.
    location.reload();
  }

  return (
    <>
      <header className="topo">
        <p className="marca">Maison &amp; Villetta</p>
        {tela.nome === "aberta" && (
          <button type="button" className="sair" onClick={encerrar}>
            Sair
          </button>
        )}
      </header>
      {tela.nome === "aberta" && (
        <nav className="partes" aria-label="Partes do painel">
          {Object.entries(PARTES).map(([endereco, nome]) => (
            <a key={endereco} href={endereco} aria-current={endereco === parte ? "page" : false}>
              {nome}
            </a>
          ))}
        </nav>
      )}
      <main>
        {tela.nome === "abrindo" && <p role="status">Abrindo o painel…</p>}
        {tela.nome === "fora" && (
          <SemResposta
            ler={ler}
            aoTentar={() => {
              setTela({ nome: "abrindo" });
              ler();
            }}
          />
        )}
        {tela.nome === "login" && <Login aviso={tela.aviso} aoEntrar={ler} />}
        {tela.nome === "aberta" &&
          (parte === "#precos" ? (
            <Precos aoPerderASessao={ler} />
          ) : (
            <Reservas tela={tela} ler={ler} />
          ))}
      </main>
    </>
  );
}

/** A parte aberta fica no endereço, então recarregar e voltar funcionam como em qualquer página. */
function useParte(): keyof typeof PARTES {
  return useSyncExternalStore(
    (avisar) => {
      addEventListener("hashchange", avisar);
      return () => removeEventListener("hashchange", avisar);
    },
    () => (location.hash === "#precos" ? "#precos" : "#reservas"),
  );
}
