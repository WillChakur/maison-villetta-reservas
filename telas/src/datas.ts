/** Um dia no formato AAAA-MM-DD, o mesmo da API. A ordem alfabética é a ordem das datas. */
export type Dia = string;

const FUSO_DA_POUSADA = "America/Sao_Paulo";
const UM_DIA = 86_400_000;

const emUtc = (dia: Dia) => new Date(`${dia}T00:00:00Z`);
const paraDia = (data: Date): Dia => data.toISOString().slice(0, 10);

// O formato sueco é AAAA-MM-DD.
const ANO_MES_DIA = new Intl.DateTimeFormat("sv-SE", { timeZone: FUSO_DA_POUSADA });
const diaNaPousada = (instante: number): Dia => ANO_MES_DIA.format(instante);

/** O dia de hoje na pousada, seja qual for o fuso do aparelho. */
export const hoje = (): Dia => diaNaPousada(Date.now());

export function somarDias(dia: Dia, dias: number): Dia {
  return paraDia(new Date(emUtc(dia).getTime() + dias * UM_DIA));
}

export function contarNoites(entrada: Dia, saida: Dia): number {
  return (emUtc(saida).getTime() - emUtc(entrada).getTime()) / UM_DIA;
}

/** De 0, domingo, a 6, sábado. */
export function diaDaSemana(dia: Dia): number {
  return emUtc(dia).getUTCDay();
}

export function inicioDoMes(dia: Dia): Dia {
  return `${dia.slice(0, 7)}-01`;
}

export function somarMeses(mes: Dia, meses: number): Dia {
  const data = emUtc(inicioDoMes(mes));
  data.setUTCMonth(data.getUTCMonth() + meses);
  return paraDia(data);
}

/** O mesmo dia em outro mês, ou o último dia dele: de 31/01 para 28/02. */
export function mesmoDiaEmOutroMes(dia: Dia, meses: number): Dia {
  const mes = somarMeses(dia, meses);
  const ultimo = somarDias(somarMeses(mes, 1), -1);
  const desejado = `${mes.slice(0, 8)}${dia.slice(8)}`;
  return desejado < ultimo ? desejado : ultimo;
}

const formato = (opcoes: Intl.DateTimeFormatOptions) =>
  new Intl.DateTimeFormat("pt-BR", { timeZone: "UTC", ...opcoes });

const SEMANA = formato({ weekday: "long" });
const COMPLETO = formato({ weekday: "long", day: "numeric", month: "long", year: "numeric" });
const MES = formato({ month: "long", year: "numeric" });
const HORA = formato({ timeZone: FUSO_DA_POUSADA, hour: "2-digit", minute: "2-digit" });
const DIA_E_HORA = formato({
  timeZone: FUSO_DA_POUSADA,
  day: "2-digit",
  month: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
});

/** sexta, 15/01 */
export function diaCurto(dia: Dia): string {
  const semana = SEMANA.format(emUtc(dia)).replace("-feira", "");
  return `${semana}, ${dia.slice(8)}/${dia.slice(5, 7)}`;
}

/** sexta, 15/01/2027, como na mensagem que a API monta para o WhatsApp */
export const diaComAno = (dia: Dia) => `${diaCurto(dia)}/${dia.slice(0, 4)}`;

/** sexta-feira, 15 de janeiro de 2027 */
export const diaCompleto = (dia: Dia) => COMPLETO.format(emUtc(dia));

/** janeiro de 2027 */
export const mesPorExtenso = (dia: Dia) => MES.format(emUtc(dia));

const ehHoje = (momento: string) => diaNaPousada(Date.parse(momento)) === hoje();

/** 14h32, ou 23/12 às 04h30 quando não é hoje. */
export function hora(momento: string): string {
  const formato = ehHoje(momento) ? HORA : DIA_E_HORA;
  return formato.format(Date.parse(momento)).replace(", ", " às ").replace(":", "h");
}

/** às 14h32, ou em 23/12 às 04h30 quando não é hoje. */
export const quando = (momento: string) => `${ehHoje(momento) ? "às" : "em"} ${hora(momento)}`;

export function contar(quantidade: number, singular: string, plural: string): string {
  return `${quantidade} ${quantidade === 1 ? singular : plural}`;
}
