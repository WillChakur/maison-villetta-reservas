const REAIS = new Intl.NumberFormat("pt-BR", {
  style: "currency",
  currency: "BRL",
  trailingZeroDisplay: "stripIfInteger",
});

/** R$ 1.200, ou R$ 1.200,50 quando há centavos. */
export const reais = (valor: number) => REAIS.format(valor);
