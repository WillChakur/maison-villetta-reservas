/** Quanto uma pessoa leva para reagir a uma mudança na tela. */
const REACAO = 700;

/** Um toque logo depois de a tela mudar mirava o que estava ali antes.
 *
 * Confirmar tira o pedido da lista, e o de baixo sobe para o lugar. Sem esta espera, o segundo
 * toque de um toque duplo confirmaria outro hóspede.
 */
export const cedoDemais = (mudouEm: number) => performance.now() - mudouEm < REACAO;
