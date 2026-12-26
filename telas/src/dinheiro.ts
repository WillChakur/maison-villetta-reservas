const REAIS = new Intl.NumberFormat("pt-BR", {
  style: "currency",
  currency: "BRL",
  trailingZeroDisplay: "stripIfInteger",
});

/** R$ 1.200, ou R$ 1.200,50 quando há centavos. */
export const reais = (valor: number) => REAIS.format(valor);

const INTEIROS = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 0 });

/** 1.200, só com reais inteiros, como no calendário do Airbnb. */
export const semCentavos = (valor: number) => INTEIROS.format(valor);

/** Lê 685, 1.888, 948,64 ou R$ 570. Nulo quando não dá para ter certeza do valor. */
export function lerReais(texto: string): number | null {
  const valor = texto.replace(/R\$|\s/g, "");
  if (!/^(\d+|\d{1,3}(\.\d{3})+)(,\d{1,2})?$/.test(valor)) return null;
  return Number(valor.replaceAll(".", "").replace(",", "."));
}
