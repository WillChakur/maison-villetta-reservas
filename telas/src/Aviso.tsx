import { type ReactNode, useEffect, useRef } from "react";

export function Aviso({ children }: { children: ReactNode }) {
  const aviso = useRef<HTMLParagraphElement>(null);
  useEffect(() => {
    // O botão que tinha o foco pode ter saído da tela junto com o que deu errado.
    if (document.activeElement === document.body) aviso.current?.focus({ preventScroll: true });
    aviso.current?.scrollIntoView({ block: "nearest" });
  }, []);
  return (
    <p className="aviso" role="alert" tabIndex={-1} ref={aviso}>
      {children}
    </p>
  );
}
