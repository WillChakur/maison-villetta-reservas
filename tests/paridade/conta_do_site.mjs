// Copiado do site por scripts/extrair_do_site.py. Não edite.
// As contas de datas e de preço, sem nada da tela. O navegador e os testes usam este mesmo arquivo.
// Os dias são textos AAAA-MM-DD, que se comparam com < e >. As contas usam UTC para nenhum fuso mudar o dia.

const DIA = 864e5;
const data = (dia) => new Date(`${dia}T00:00:00Z`);
const texto = (d) => d.toISOString().slice(0, 10);
const centavos = (valor) => Math.round(valor * 100) / 100;

export const somaDias = (dia, n) => texto(new Date(+data(dia) + n * DIA));
export const noitesEntre = (entrada, saida) => Math.round((data(saida) - data(entrada)) / DIA);
export const diaDaSemana = (dia) => data(dia).getUTCDay();
export function primeiroDoMes(dia, n = 0) {
  const d = data(dia);
  return texto(new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + n, 1)));
}

const temporadaDe = (tabela, noite) => tabela.temporadas.find((t) => noite >= t.de && noite <= t.ate);

export const minimoDeNoites = (tabela, entrada) => temporadaDe(tabela, entrada)?.minimoNoites ?? tabela.minimoNoites;

// O menor preço entre as noites copiadas do Airbnb. Sem nenhuma, vale a tabela do site.
export function aPartirDe(tabela, chale, hoje) {
  const { diaria, fimDeSemana = diaria } = tabela.tarifas[chale];
  const abertas = Object.entries(tabela.airbnb[chale].noites).filter(([noite]) => noite >= hoje).map(([, preco]) => Math.ceil(preco));
  return Math.min(...(abertas.length ? abertas : [diaria, fimDeSemana]));
}

// O Airbnb dá o desconto semanal a partir de 7 noites.
const NOITES_DA_SEMANA = 7;

// As noites copiadas do Airbnb custam o mesmo que lá: o preço de cada uma, os descontos do anúncio e o total arredondado para cima.
// O desconto de semana vale para a estadia inteira e toma o lugar do de última hora. O sistema de reservas repete esta conta em Python.
function linhasDoAirbnb({ semana, ultimaHora, diasDaUltimaHora }, noites, ehEstadiaInteira, hoje) {
  if (!noites.length) return [];
  const perto = ({ noite }) => noite <= somaDias(hoje, diasDaUltimaHora);
  const somar = (porcento) => Math.ceil(noites.reduce((soma, n) => soma + Math.round((Math.round(n.preco * 100) * (100 - porcento(n))) / 100), 0) / 100);
  const cheio = somar(() => 0), linhas = [{ rotulo: noites.length > 1 ? 'valor médio da noite' : '', noites: noites.length, diaria: Math.round((cheio * 100) / noites.length) / 100, subtotal: cheio }];
  if (semana && ehEstadiaInteira && noites.length >= NOITES_DA_SEMANA) {
    linhas.push({ nome: 'Desconto de estadia longa', rotulo: `${semana}% a partir de ${NOITES_DA_SEMANA} noites`, subtotal: somar(() => semana) - cheio });
  } else if (ultimaHora && perto(noites[0])) {
    linhas.push({ nome: 'Desconto de última hora', rotulo: `${ultimaHora}% nas noites dos próximos ${diasDaUltimaHora} dias`, subtotal: somar((n) => (perto(n) ? ultimaHora : 0)) - cheio });
  }
  return linhas;
}

export function calcularEstadia(tabela, chale, entrada, saida, hoje) {
  const normal = tabela.tarifas[chale], airbnb = tabela.airbnb[chale], linhas = [], noAirbnb = [];
  for (let noite = entrada; noite < saida; noite = somaDias(noite, 1)) {
    const preco = airbnb.noites[noite];
    if (preco !== undefined) { noAirbnb.push({ noite, preco }); continue; }
    const temporada = temporadaDe(tabela, noite), especial = temporada?.tarifas[chale], tarifa = especial ?? normal;
    const variaNaSemana = tarifa.fimDeSemana !== undefined, ehFimDeSemana = variaNaSemana && [5, 6].includes(diaDaSemana(noite));
    const diaria = ehFimDeSemana ? tarifa.fimDeSemana : tarifa.diaria;
    const rotulo = [especial && temporada.nome, variaNaSemana && (ehFimDeSemana ? 'sexta e sábado' : 'domingo a quinta')].filter(Boolean).join(', ');
    const igual = linhas.find((l) => l.rotulo === rotulo && l.diaria === diaria);
    if (igual) { igual.noites += 1; igual.subtotal = centavos(igual.subtotal + diaria); } else linhas.push({ rotulo, noites: 1, diaria, subtotal: diaria });
  }
  linhas.unshift(...linhasDoAirbnb(airbnb.descontos, noAirbnb, !linhas.length, hoje));
  const total = centavos(linhas.reduce((soma, l) => soma + l.subtotal, 0) + normal.limpeza);
  return { linhas, limpeza: normal.limpeza, total, sinal: tabela.sinal ? centavos(total * tabela.sinal) : null };
}
