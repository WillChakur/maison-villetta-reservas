import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from reservas.dominio.chales import Chale
from reservas.dominio.datas import Estadia
from reservas.dominio.precos import (
    Linha,
    TabelaDePrecos,
    calcular_estadia,
    carregar_tabela,
    formatar_reais,
)

PRECOS = Path(__file__).resolve().parents[1] / "dados/precos.json"


def tabela(**mudancas: Any) -> str:
    return json.dumps(json.loads(PRECOS.read_text("utf-8")) | mudancas)


def temporada(nome: str, de: str, ate: str) -> dict[str, Any]:
    return {"nome": nome, "de": de, "ate": ate, "tarifas": {"maison": {"diaria": 500}}}


def test_fim_de_semana_e_dias_de_semana_em_linhas_separadas() -> None:
    cotacao = calcular_estadia(
        carregar_tabela(PRECOS), Chale.MAISON, Estadia(date(2027, 1, 15), date(2027, 1, 18))
    )

    assert cotacao.linhas == (
        Linha("sexta e sábado", 2, 430_00),
        Linha("domingo a quinta", 1, 340_00),
    )
    assert (cotacao.limpeza, cotacao.total, cotacao.sinal) == (0, 1200_00, 600_00)


def test_reveillon_cobra_a_temporada_e_volta_ao_preco_normal_no_meio_da_estadia() -> None:
    precos = carregar_tabela(PRECOS)

    cotacao = calcular_estadia(precos, Chale.MAISON, Estadia(date(2026, 12, 29), date(2027, 1, 3)))

    assert precos.minimo_de_noites(date(2026, 12, 29)) == 3
    assert cotacao.linhas == (Linha("Réveillon", 4, 500_00), Linha("sexta e sábado", 1, 430_00))
    assert cotacao.total == 2430_00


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
