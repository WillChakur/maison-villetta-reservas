"""O servidor precisa cobrar exatamente o que o site mostra.

O valor esperado sai do JavaScript publicado no site, executado pelo Node.
"""

import json
import random
import shutil
import subprocess
from collections.abc import Callable
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

import pytest

from reservas.dominio.chales import Chale
from reservas.dominio.datas import Estadia
from reservas.dominio.precos import (
    Descontos,
    PrecosDoAirbnb,
    TabelaDePrecos,
    calcular_estadia,
    calcular_sinal,
    carregar_tabela,
    em_reais,
)

RAIZ = Path(__file__).resolve().parents[1]
PRECOS = RAIZ / "dados/precos.json"
HOJE = date(2026, 12, 26)
SEM_AIRBNB: dict[str, Any] = {
    chale.value: {
        "noites": {},
        "descontos": {"semana": 0, "ultimaHora": 0, "diasDaUltimaHora": 14},
    }
    for chale in Chale
}

# A tabela, o chalé, a entrada, a saída e o dia em que a pessoa abre o site.
type Caso = tuple[int, str, str, str, str]
type Resposta = dict[str, Any]
type Precos = tuple[TabelaDePrecos, dict[Chale, PrecosDoAirbnb]]


def ler_como_o_sistema(tabela: dict[str, Any]) -> Precos:
    """A página recebe a tabela e os preços do Airbnb juntos. No sistema, eles vêm do banco."""
    da_tabela = {campo: valor for campo, valor in tabela.items() if campo != "airbnb"}
    do_airbnb = {
        Chale(chale): PrecosDoAirbnb(
            {date.fromisoformat(n): round(reais * 100) for n, reais in dados["noites"].items()},
            Descontos(
                dados["descontos"]["semana"],
                dados["descontos"]["ultimaHora"],
                dados["descontos"]["diasDaUltimaHora"],
            ),
        )
        for chale, dados in tabela["airbnb"].items()
    }
    return TabelaDePrecos.model_validate_json(json.dumps(da_tabela)), do_airbnb


def perguntar_ao_site(tabelas: list[Any], casos: list[Caso]) -> list[Resposta]:
    node = shutil.which("node")
    assert node, "o teste de paridade precisa do Node.js (docker compose run --rm testes já traz)"
    processo = subprocess.run(
        [node, str(RAIZ / "tests/paridade/executar.mjs")],
        input=json.dumps({"tabelas": tabelas, "casos": casos}).encode(),
        capture_output=True,
        check=True,
    )
    respostas: list[Resposta] = json.loads(processo.stdout)
    return respostas


def responder_como_o_site(precos: Precos, caso: Caso) -> Resposta:
    tabela, do_airbnb = precos
    chale = Chale(caso[1])
    entrada, saida, hoje = (date.fromisoformat(dia) for dia in caso[2:])
    estadia = Estadia(entrada, saida)
    cotacao = calcular_estadia(tabela, do_airbnb[chale], chale, estadia, hoje)
    linhas: list[dict[str, Any]] = [
        {
            "rotulo": linha.rotulo,
            "noites": linha.noites,
            "diaria": em_reais(linha.diaria),
            "subtotal": em_reais(linha.subtotal),
        }
        for linha in cotacao.linhas
    ]
    if cotacao.desconto:
        # O site mostra o desconto logo abaixo das noites do Airbnb, que vêm primeiro.
        desconto = {
            "nome": cotacao.desconto.nome,
            "rotulo": cotacao.desconto.rotulo,
            "subtotal": -em_reais(cotacao.desconto.valor),
        }
        linhas.insert(1, desconto)
    return {
        "linhas": linhas,
        "limpeza": em_reais(cotacao.limpeza),
        "total": em_reais(cotacao.total),
        "sinal": None if cotacao.sinal is None else em_reais(cotacao.sinal),
        "minimoNoites": tabela.minimo_de_noites(estadia.entrada),
    }


def casos_do_calendario_inteiro() -> list[Caso]:
    """Toda entrada de 20/12/2026 a 10/01/2028: passa por todas as temporadas e pelo fim delas."""
    inicio = date(2026, 12, 20)
    entradas = [inicio + timedelta(days=n) for n in range((date(2028, 1, 10) - inicio).days + 1)]
    return [
        (
            0,
            chale.value,
            entrada.isoformat(),
            (entrada + timedelta(days=noites)).isoformat(),
            HOJE.isoformat(),
        )
        for chale in Chale
        for entrada in entradas
        for noites in (1, 2, 3, 5, 9, 30)
    ]


def tabelas_com_centavos(quantas: int) -> list[Any]:
    """Preços inventados com centavos, onde os arredondamentos aparecem.

    De 0 a 9 em cada 10 noites têm o preço do Airbnb, então há estadias inteiras e misturadas.
    """
    sorteio = random.Random(2027)
    base = json.loads(PRECOS.read_text("utf-8"))

    def preco() -> float:
        return sorteio.randint(1, 90_000) / 100

    def do_airbnb() -> dict[str, Any]:
        copiadas = sorteio.randint(0, 10)
        return {
            "noites": {
                (date(2027, 1, 1) + timedelta(days=n)).isoformat(): preco()
                for n in range(400)
                if sorteio.randint(1, 10) <= copiadas
            },
            "descontos": {
                "semana": sorteio.choice([0, 0, 15, 20, 33]),
                "ultimaHora": sorteio.choice([0, 1, 5, 12]),
                "diasDaUltimaHora": sorteio.choice([2, 14, 28]),
            },
        }

    return [
        {
            **base,
            "sinal": sorteio.choice([0.5, 0.5, 0.3, 0.25, None]),
            "tarifas": {
                chale.value: {"diaria": preco(), "fimDeSemana": preco(), "limpeza": preco()}
                for chale in Chale
            },
            "airbnb": {chale.value: do_airbnb() for chale in Chale},
        }
        for _ in range(quantas)
    ]


def casos_com_centavos(quantas_tabelas: int) -> list[Caso]:
    sorteio = random.Random(2028)
    return [
        (
            tabela,
            sorteio.choice(list(Chale)).value,
            (entrada := date(2027, 1, 1) + timedelta(days=sorteio.randint(0, 360))).isoformat(),
            (entrada + timedelta(days=sorteio.randint(1, 30))).isoformat(),
            (entrada - timedelta(days=sorteio.randint(0, 20))).isoformat(),
        )
        for tabela in range(quantas_tabelas)
        for _ in range(10)
    ]


def test_tabela_publicada_da_o_mesmo_resultado_do_site() -> None:
    casos = casos_do_calendario_inteiro()
    publicada = json.loads(PRECOS.read_text("utf-8")) | {"airbnb": SEM_AIRBNB}
    precos = ler_como_o_sistema(publicada)

    do_site = perguntar_ao_site([publicada], casos)

    divergencias = [
        (caso, esperado)
        for caso, esperado in zip(casos, do_site, strict=True)
        if responder_como_o_site(precos, caso) != esperado
    ]
    assert precos[0] == carregar_tabela(PRECOS)
    assert len(casos) == 6_966
    assert divergencias == []


def test_precos_com_centavos_do_airbnb_e_da_tabela_dao_o_mesmo_resultado_do_site() -> None:
    brutas = tabelas_com_centavos(300)
    tabelas = [ler_como_o_sistema(tabela) for tabela in brutas]
    casos = casos_com_centavos(len(tabelas))

    do_site = perguntar_ao_site(brutas, casos)

    divergencias = [
        (caso, esperado)
        for caso, esperado in zip(casos, do_site, strict=True)
        if responder_como_o_site(tabelas[caso[0]], caso) != esperado
    ]
    nomes = [linha.get("nome") for resposta in do_site for linha in resposta["linhas"]]
    assert len(casos) == 3_000
    assert divergencias == []
    assert nomes.count("Desconto de estadia longa") > 100
    assert nomes.count("Desconto de última hora") > 100


def sinal_com_round(total: int, fracao: float) -> int:
    return round(total / 100 * fracao * 100)


def sinal_com_decimal(total: int, fracao: float) -> int:
    return int((total * Decimal(str(fracao))).quantize(Decimal(1), ROUND_HALF_UP))


@pytest.mark.parametrize("alternativa", [sinal_com_round, sinal_com_decimal])
def test_controle_negativo_outros_arredondamentos_divergem_do_site(
    alternativa: Callable[[int, float], int],
) -> None:
    """Prova que os casos com centavos pegam uma diferença de 1 centavo."""
    brutas = tabelas_com_centavos(300)
    casos = casos_com_centavos(len(brutas))

    totais_e_sinais = [
        (round(resposta["total"] * 100), brutas[caso[0]]["sinal"], round(resposta["sinal"] * 100))
        for caso, resposta in zip(casos, perguntar_ao_site(brutas, casos), strict=True)
        if resposta["sinal"] is not None
    ]

    assert all(calcular_sinal(total, fracao) == sinal for total, fracao, sinal in totais_e_sinais)
    assert any(alternativa(total, fracao) != sinal for total, fracao, sinal in totais_e_sinais)
