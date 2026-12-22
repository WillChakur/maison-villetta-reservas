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
    TabelaDePrecos,
    calcular_estadia,
    calcular_sinal,
    carregar_tabela,
    em_reais,
)

RAIZ = Path(__file__).resolve().parents[1]
PRECOS = RAIZ / "dados/precos.json"

type Caso = tuple[int, str, str, str]
type Resposta = dict[str, Any]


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


def responder_como_o_site(tabela: TabelaDePrecos, caso: Caso) -> Resposta:
    _, chale, entrada, saida = caso
    estadia = Estadia(date.fromisoformat(entrada), date.fromisoformat(saida))
    cotacao = calcular_estadia(tabela, Chale(chale), estadia)
    return {
        "linhas": [
            {
                "rotulo": linha.rotulo,
                "noites": linha.noites,
                "diaria": em_reais(linha.diaria),
                "subtotal": em_reais(linha.subtotal),
            }
            for linha in cotacao.linhas
        ],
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
        (0, chale.value, entrada.isoformat(), (entrada + timedelta(days=noites)).isoformat())
        for chale in Chale
        for entrada in entradas
        for noites in (1, 2, 3, 5, 9, 30)
    ]


def tabelas_com_centavos(quantas: int) -> list[Any]:
    """Tabelas inventadas com centavos, onde o arredondamento do sinal aparece."""
    sorteio = random.Random(2027)
    base = json.loads(PRECOS.read_text("utf-8"))

    def preco() -> float:
        return sorteio.randint(1, 90_000) / 100

    return [
        {
            **base,
            "sinal": sorteio.choice([0.5, 0.5, 0.3, 0.25, None]),
            "tarifas": {
                chale.value: {"diaria": preco(), "fimDeSemana": preco(), "limpeza": preco()}
                for chale in Chale
            },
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
        )
        for tabela in range(quantas_tabelas)
        for _ in range(10)
    ]


def test_tabela_publicada_da_o_mesmo_resultado_do_site() -> None:
    casos = casos_do_calendario_inteiro()
    tabela = carregar_tabela(PRECOS)

    do_site = perguntar_ao_site([json.loads(PRECOS.read_text("utf-8"))], casos)

    divergencias = [
        (caso, esperado)
        for caso, esperado in zip(casos, do_site, strict=True)
        if responder_como_o_site(tabela, caso) != esperado
    ]
    assert len(casos) == 6_966
    assert divergencias == []


def test_tabelas_com_centavos_dao_o_mesmo_resultado_do_site() -> None:
    brutas = tabelas_com_centavos(300)
    tabelas = [TabelaDePrecos.model_validate_json(json.dumps(tabela)) for tabela in brutas]
    casos = casos_com_centavos(len(tabelas))

    do_site = perguntar_ao_site(brutas, casos)

    divergencias = [
        (caso, esperado)
        for caso, esperado in zip(casos, do_site, strict=True)
        if responder_como_o_site(tabelas[caso[0]], caso) != esperado
    ]
    assert len(casos) == 3_000
    assert divergencias == []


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
