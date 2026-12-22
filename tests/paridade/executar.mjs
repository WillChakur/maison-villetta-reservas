// Lê casos em JSON da entrada padrão e responde com o que o código do site calcula para cada um.
import { text } from "node:stream/consumers";
import { calcularEstadia, minimoDeNoites } from "./motor_do_site.mjs";

const { tabelas, casos } = JSON.parse(await text(process.stdin));

const respostas = casos.map(([tabela, chale, entrada, saida]) => ({
  ...calcularEstadia(tabelas[tabela], chale, entrada, saida),
  minimoNoites: minimoDeNoites(tabelas[tabela], entrada),
}));

process.stdout.write(JSON.stringify(respostas));
