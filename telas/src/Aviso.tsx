import { type ReactNode, useEffect, useRef } from "react";

type Props = { bom?: boolean; children: ReactNode };

export function Aviso({ bom = false, children }: Props) {
  const aviso = useRef<HTMLParagraphElement>(null);
  useEffect(() => {
    // O botão que tinha o foco pode ter saído da tela junto com o que deu errado.
    if (document.activeElement === document.body) aviso.current?.focus({ preventScroll: true });
    aviso.current?.scrollIntoView({ block: "nearest" });
  }, []);
  return (
    <p className={bom ? "aviso aviso-bom" : "aviso"} role="alert" tabIndex={-1} ref={aviso}>
      {children}
    </p>
  );
}
