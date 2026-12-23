import { expect, test } from "@playwright/test";
import {
  cabe,
  escolher,
  type Janela,
  NADA,
  type Selecao,
  situacaoDoDia,
} from "../src/calendario/selecao.ts";
import { mesmoDiaEmOutroMes } from "../src/datas.ts";

// As noites de 15 e 16 estão ocupadas. No dia 17, o hóspede delas sai.
const janela: Janela = {
  hoje: "2027-01-10",
  fim: "2028-01-11",
  ocupado: [["2027-01-15", "2027-01-17"]],
};
const entrada = (dia: string): Selecao => ({ fase: "entrada", entrada: dia });
const tocar = (...dias: string[]) =>
  dias.reduce<Selecao>((selecao, dia) => escolher(dia, selecao, janela), NADA);

test("o dia em que outro hóspede entra serve para a saída, mas não para a entrada", () => {
  expect(tocar("2027-01-13", "2027-01-15")).toEqual({
    fase: "completa",
    entrada: "2027-01-13",
    saida: "2027-01-15",
  });
  expect(tocar("2027-01-15")).toEqual(NADA);
});

test("o dia em que outro hóspede sai serve para a entrada", () => {
  expect(tocar("2027-01-17")).toEqual(entrada("2027-01-17"));
});

test("a estadia não passa por cima de uma noite ocupada", () => {
  expect(tocar("2027-01-13", "2027-01-16")).toEqual(entrada("2027-01-13"));
  expect(tocar("2027-01-13", "2027-01-20")).toEqual(entrada("2027-01-20"));
});

test("tocar de novo na entrada desmarca, e um dia anterior vira a nova entrada", () => {
  expect(tocar("2027-01-13", "2027-01-13")).toEqual(NADA);
  expect(tocar("2027-01-13", "2027-01-12")).toEqual(entrada("2027-01-12"));
});

test("o último dia da agenda só serve para a saída", () => {
  expect(tocar("2028-01-11")).toEqual(NADA);
  expect(situacaoDoDia("2028-01-11", NADA, janela)).toBe("fora");
  expect(tocar("2028-01-09", "2028-01-11")).toMatchObject({ saida: "2028-01-11" });
  expect(tocar("2028-01-09", "2028-01-12")).toEqual(entrada("2028-01-09"));
});

test("a escolha só continua valendo se as noites estão livres na agenda nova", () => {
  const completa = (entrada: string, saida: string): Selecao => ({
    fase: "completa",
    entrada,
    saida,
  });
  expect(cabe(completa("2027-01-13", "2027-01-15"), janela)).toBe(true);
  expect(cabe(completa("2027-01-13", "2027-01-16"), janela)).toBe(false);
  expect(cabe(completa("2027-01-17", "2027-01-19"), janela)).toBe(true);
  expect(cabe(entrada("2027-01-16"), janela)).toBe(false);
  expect(cabe(entrada("2027-01-09"), janela)).toBe(false);
});

test("mudar de mês no dia 31 para no último dia do mês mais curto", () => {
  expect(mesmoDiaEmOutroMes("2027-01-31", 1)).toBe("2027-02-28");
  expect(mesmoDiaEmOutroMes("2028-01-31", 1)).toBe("2028-02-29");
  expect(mesmoDiaEmOutroMes("2027-01-15", -1)).toBe("2026-12-15");
});
