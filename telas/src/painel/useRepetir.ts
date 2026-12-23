import { useEffect, useEffectEvent } from "react";

const INTERVALO = 30_000;

/** Lê de novo a cada meio minuto e na volta à aba, porque no celular o relógio dela para. */
export function useRepetir(ler: () => void): void {
  const seVisivel = useEffectEvent(() => {
    if (!document.hidden) ler();
  });
  useEffect(() => {
    const repetir = () => seVisivel();
    const intervalo = setInterval(repetir, INTERVALO);
    document.addEventListener("visibilitychange", repetir);
    return () => {
      clearInterval(intervalo);
      document.removeEventListener("visibilitychange", repetir);
    };
  }, []);
}
