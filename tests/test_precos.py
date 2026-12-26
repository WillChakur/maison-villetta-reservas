import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from reservas.dominio.chales import Chale
from reservas.dominio.datas import Estadia
from reservas.dominio.precos import (
    Descontos,
    Linha,
    PrecosDoAirbnb,
    TabelaDePrecos,
    calcular_estadia,
    carregar_tabela,
    copiar_do_airbnb,
    formatar_reais,
)

PRECOS = Path(__file__).resolve().parents[1] / "dados/precos.json"
SEM_AIRBNB = PrecosDoAirbnb({})
HOJE = date(2026, 12, 26)


def tabela(**mudancas: Any) -> str:
    return json.dumps(json.loads(PRECOS.read_text("utf-8")) | mudancas)


def temporada(nome: str, de: str, ate: str) -> dict[str, Any]:
    return {"nome": nome, "de": de, "ate": ate, "tarifas": {"maison": {"diaria": 500}}}


def test_fim_de_semana_e_dias_de_semana_em_linhas_separadas() -> None:
    estadia = Estadia(date(2027, 1, 15), date(2027, 1, 18))

    cotacao = calcular_estadia(carregar_tabela(PRECOS), SEM_AIRBNB, Chale.MAISON, estadia, HOJE)

    assert cotacao.linhas == (
        Linha("sexta e sábado", 2, 430_00, 860_00),
        Linha("domingo a quinta", 1, 340_00, 340_00),
    )
    assert cotacao.desconto is None
    assert (cotacao.limpeza, cotacao.total, cotacao.sinal) == (0, 1200_00, 600_00)


def test_reveillon_cobra_a_temporada_e_volta_ao_preco_normal_no_meio_da_estadia() -> None:
    precos = carregar_tabela(PRECOS)
    estadia = Estadia(date(2026, 12, 29), date(2027, 1, 3))

    cotacao = calcular_estadia(precos, SEM_AIRBNB, Chale.MAISON, estadia, HOJE)

    assert precos.minimo_de_noites(date(2026, 12, 29)) == 3
    assert cotacao.linhas == (
        Linha("Réveillon", 4, 500_00, 2000_00),
        Linha("sexta e sábado", 1, 430_00, 430_00),
    )
    assert cotacao.total == 2430_00


@pytest.mark.parametrize(
    ("dias", "hoje", "total", "desconto"),
    [
        ((4, 6), date(2026, 12, 25), 411_00, None),
        ((4, 11), date(2027, 1, 3), 1190_00, ("20% a partir de 7 noites", 297_00)),
        ((5, 7), date(2027, 1, 3), 420_00, ("5% nas noites dos próximos 2 dias", 10_00)),
        ((5, 7), date(2027, 1, 2), 430_00, None),
        ((5, 12), date(2026, 12, 25), 1626_00, None),
    ],
    ids=[
        "o preço copiado vale mais que o da tabela, e 410,40 sobe para 411",
        "o desconto de semana toma o lugar do de última hora",
        "só a noite do dia 5 está a dois dias de hoje",
        "ainda longe das duas noites",
        "com uma noite da tabela no meio, não há desconto de semana",
    ],
)
def test_noites_copiadas_do_airbnb_seguem_o_preco_e_os_descontos_de_la(
    dias: tuple[int, int], hoje: date, total: int, desconto: tuple[str, int] | None
) -> None:
    # De segunda, 04/01/2027, a domingo, 10/01/2027. A noite de 11/01 segue a tabela.
    copiados = [200_40, 210_00, 220_00, 206_00, 207_00, 218_00, 225_00]
    do_airbnb = PrecosDoAirbnb(
        {date(2027, 1, 4 + n): preco for n, preco in enumerate(copiados)},
        Descontos(semana=20, ultima_hora=5, dias_da_ultima_hora=2),
    )
    estadia = Estadia(date(2027, 1, dias[0]), date(2027, 1, dias[1]))

    cotacao = calcular_estadia(carregar_tabela(PRECOS), do_airbnb, Chale.MAISON, estadia, hoje)

    dado = cotacao.desconto and (cotacao.desconto.rotulo, cotacao.desconto.valor)
    assert (cotacao.total, dado) == (total, desconto)


@pytest.mark.parametrize("porcento", [0, 1, 5, 12, 33, 99])
def test_o_calendario_mostra_de_volta_o_valor_copiado(porcento: int) -> None:
    """Se a anfitriã digita 685, ela vê 685, mesmo com o desconto já dentro do valor."""
    descontos = Descontos(ultima_hora=porcento, dias_da_ultima_hora=14)
    noites = Estadia(HOJE, HOJE + timedelta(days=30))

    for reais in range(100, 5_001):
        digitado = reais * 100
        copiados = copiar_do_airbnb(noites, digitado, None, descontos, HOJE)
        assert PrecosDoAirbnb(copiados, descontos).de_hoje(HOJE, HOJE) == digitado
        assert copiados[HOJE + timedelta(days=15)] == digitado


def test_sexta_e_sabado_podem_ter_outro_preco() -> None:
    noites = Estadia(date(2027, 1, 14), date(2027, 1, 18))

    copiados = copiar_do_airbnb(noites, 340_00, 430_00, Descontos(), HOJE)

    assert list(copiados.values()) == [340_00, 430_00, 430_00, 340_00]


@pytest.mark.parametrize(
    ("mudancas", "motivo"),
    [
        ({"tarifas": {"maison": {"diaria": 340, "limpeza": 0}}}, "faltam tarifas"),
        (
            {
                "temporadas": [
                    temporada("Natal", "2026-12-23", "2026-12-25"),
                    temporada("Férias", "2026-12-25", "2027-01-10"),
                ]
            },
            "se sobrepõem",
        ),
        (
            {"temporadas": [temporada("Invertida", "2027-02-10", "2027-02-01")]},
            "termina antes de começar",
        ),
        ({"minimoNoites": 0}, "greater than or equal to 1"),
        ({"sinal": 1.5}, "less than or equal to 1"),
        ({"desconto": 10}, "Extra inputs"),
    ],
)
def test_tabela_com_erro_impede_a_api_de_iniciar(mudancas: dict[str, Any], motivo: str) -> None:
    with pytest.raises(ValidationError, match=motivo):
        TabelaDePrecos.model_validate_json(tabela(**mudancas))


@pytest.mark.parametrize("diaria", [0, -10, 0.125, "340", True, None])
def test_diaria_precisa_ser_um_valor_em_reais_e_centavos(diaria: object) -> None:
    tarifas = {chale.value: {"diaria": diaria, "limpeza": 0} for chale in Chale}

    with pytest.raises(ValidationError):
        TabelaDePrecos.model_validate_json(tabela(tarifas=tarifas))


@pytest.mark.parametrize(
    ("centavos", "texto"),
    [
        (1200_00, "R$ 1.200"),
        (170_17, "R$ 170,17"),
        (50, "R$ 0,50"),
        (12_345_678_05, "R$ 12.345.678,05"),
    ],
)
def test_reais_como_se_escreve_no_brasil(centavos: int, texto: str) -> None:
    assert formatar_reais(centavos) == texto
