import { type FormEvent, useEffect, useRef, useState } from "react";
import { Aviso } from "../Aviso.tsx";
import { entrar } from "./api.ts";

type Props = { aviso: string; aoEntrar: () => Promise<void> };

export function Login({ aviso, aoEntrar }: Props) {
  const [recusa, setRecusa] = useState(aviso);
  const [entrando, setEntrando] = useState(false);
  const senha = useRef<HTMLInputElement>(null);
  useEffect(() => {
    senha.current?.focus();
  }, []);

  async function enviar(evento: FormEvent) {
    evento.preventDefault();
    if (entrando) return;
    setEntrando(true);
    setRecusa("");
    const resposta = await entrar(senha.current?.value ?? "");
    if (resposta.tipo === "certo") await aoEntrar();
    else if (resposta.tipo === "recusa") setRecusa(resposta.mensagem);
    else setRecusa("O sistema de reservas não respondeu. Tente de novo.");
    setEntrando(false);
  }

  return (
    <form className="entrada" onSubmit={enviar}>
      <h1>Painel da anfitriã</h1>
      {recusa && <Aviso>{recusa}</Aviso>}
      <label className="campo">
        Senha
        <input type="password" autoComplete="current-password" required ref={senha} />
      </label>
      <button type="submit" className="botao" aria-disabled={entrando}>
        {entrando ? "Entrando…" : "Entrar"}
      </button>
    </form>
  );
}
