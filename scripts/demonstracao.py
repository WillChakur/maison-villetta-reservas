"""Enche a demonstração de pedidos inventados e recomeça toda madrugada.

Apaga todos os pedidos e bloqueios. Por isso fica fora da imagem da API, e só o
infra/compose.demo.yml o usa.
"""

import asyncio
import os
import sys
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from time import sleep

from psycopg.conninfo import conninfo_to_dict

from reservas.config import TABELA_DE_PRECOS
from reservas.db import Pool, criar_pool
from reservas.dominio.chales import Chale
from reservas.dominio.datas import FUSO, Estadia, Relogio, agora
from reservas.dominio.precos import calcular_estadia, carregar_tabela
from reservas.repositorio import Repositorio

BANCO = "demonstracao"
HORA_DA_LIMPEZA = time(4, tzinfo=FUSO)
# O compose.demo.yml espera este arquivo para dizer que a demonstração está pronta.
PRONTO = Path("/tmp/exemplos-prontos")  # noqa: S108


@dataclass(frozen=True, slots=True)
class Exemplo:
    chale: Chale
    em_dias: int
    noites: int
    feito_ha: timedelta = timedelta()

    def estadia(self, hoje: date) -> Estadia:
        entrada = hoje + timedelta(days=self.em_dias)
        return Estadia(entrada, entrada + timedelta(days=self.noites))


# As datas desviam das que scripts/agendas_de_exemplo.py ocupa.
ESPERANDO_O_SINAL = (
    Exemplo(Chale.VILLETTA, em_dias=9, noites=3, feito_ha=timedelta(minutes=6)),
    Exemplo(Chale.PIEMONT, em_dias=17, noites=4, feito_ha=timedelta(minutes=21)),
    Exemplo(Chale.MAISON, em_dias=27, noites=3, feito_ha=timedelta(hours=9)),
)
CONFIRMADOS = (
    Exemplo(Chale.PIEMONT, em_dias=3, noites=3, feito_ha=timedelta(days=5)),
    Exemplo(Chale.VILLETTA, em_dias=15, noites=3, feito_ha=timedelta(days=3)),
    Exemplo(Chale.MAISON, em_dias=33, noites=4, feito_ha=timedelta(days=2)),
)
BLOQUEIO = Exemplo(Chale.PIEMONT, em_dias=24, noites=3)


def proxima_limpeza(momento: datetime) -> datetime:
    hoje = datetime.combine(momento, HORA_DA_LIMPEZA)
    return hoje if momento < hoje else hoje + timedelta(days=1)


async def recomecar(pool: Pool, momento: datetime) -> None:
    """Apaga o que os visitantes fizeram e grava os mesmos exemplos. Pode repetir."""
    async with pool.connection() as conexao:
        # As reservas das agendas externas ficam, porque a API cuida delas.
        await conexao.execute("DELETE FROM ocupacoes WHERE origem IN ('direta', 'bloqueio')")

    hoje = momento.date()
    tabela = carregar_tabela(TABELA_DE_PRECOS)
    repositorio = Repositorio(pool, parado_em(momento))
    for exemplo in ESPERANDO_O_SINAL + CONFIRMADOS:
        estadia = exemplo.estadia(hoje)
        cotacao = calcular_estadia(tabela, exemplo.chale, estadia)
        na_hora_do_pedido = Repositorio(pool, parado_em(momento - exemplo.feito_ha))
        pedido = await na_hora_do_pedido.criar_pedido(exemplo.chale, estadia, 2, cotacao)
        if exemplo in CONFIRMADOS:
            await repositorio.confirmar(pedido.codigo)
    await repositorio.bloquear(BLOQUEIO.chale, BLOQUEIO.estadia(hoje))

    async with pool.connection() as conexao:
        # Com os 30 minutos de um pedido normal, quase ninguém acharia um esperando o sinal.
        await conexao.execute(
            "UPDATE ocupacoes SET expira_em = %s "
            "WHERE estado = 'aguardando_sinal' AND expira_em > %s",
            [proxima_limpeza(momento), momento],
        )


def parado_em(momento: datetime) -> Relogio:
    return lambda: momento


async def limpar(url: str, momento: datetime) -> None:
    async with criar_pool(url) as pool:
        await recomecar(pool, momento)


if __name__ == "__main__":
    url = os.environ["DATABASE_URL"]
    if conninfo_to_dict(url).get("dbname") != BANCO:
        sys.exit(f"Este script apaga todos os pedidos e só roda em um banco chamado {BANCO}.")
    while True:
        inicio = agora()
        asyncio.run(limpar(url, inicio))
        PRONTO.touch()
        print(f"Exemplos prontos em {inicio}. A próxima limpeza é em {proxima_limpeza(inicio)}.")
        while agora() < proxima_limpeza(inicio):
            sleep(30)
