"""Os pedidos da demonstração, do jeito que o visitante os vê no painel."""

import subprocess
import sys
from datetime import date, datetime
from typing import Any

import pytest

from agendas_de_exemplo import AGENDAS
from demonstracao import (
    BLOQUEIO,
    CONFIRMADOS,
    ESPERANDO_O_SINAL,
    Exemplo,
    proxima_limpeza,
    recomecar,
)
from reservas.config import RAIZ
from reservas.db import Pool
from reservas.dominio.chales import Chale
from reservas.dominio.datas import FUSO
from tests.conftest import ANFITRIA, Cliente, Relogio

pytestmark = pytest.mark.anyio

PAINEL = "/api/v1/admin/pedidos"


async def painel(api: Cliente) -> list[dict[str, Any]]:
    lista: list[dict[str, Any]] = (await api.get(PAINEL, headers=ANFITRIA)).json()
    return lista


def sem_codigo(lista: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{campo: v for campo, v in item.items() if campo != "codigo"} for item in lista]


async def test_a_limpeza_apaga_o_que_o_visitante_fez_e_traz_os_seis_pedidos_de_volta(
    api: Cliente, pool: Pool, relogio: Relogio
) -> None:
    await recomecar(pool, relogio())
    exemplos = await painel(api)

    for item in exemplos:
        await api.post(f"{PAINEL}/{item['codigo']}/cancelar", headers=ANFITRIA)
    nas_datas_de_um_exemplo = {c: exemplos[0][c] for c in ("chale", "entrada", "saida")}
    pedido = await api.post("/api/v1/pedidos", json=nas_datas_de_um_exemplo | {"pessoas": 1})
    assert pedido.status_code == 201
    assert [item["codigo"] for item in await painel(api)] == [pedido.json()["codigo"]]
    await recomecar(pool, relogio())

    assert sem_codigo(await painel(api)) == sem_codigo(exemplos)
    assert [item["origem"] for item in exemplos].count("direta") == 6
    assert [item["origem"] for item in exemplos].count("bloqueio") == 1


async def test_dois_pedidos_esperam_o_sinal_ate_a_limpeza_e_um_ja_venceu(
    api: Cliente, pool: Pool, relogio: Relogio
) -> None:
    await recomecar(pool, relogio())
    relogio.avancar(hours=15, minutes=59)

    esperando = [item for item in await painel(api) if item["estado"] != "confirmada"]

    assert sorted(item["expiraEm"] or "vencido" for item in esperando) == [
        "2027-01-11T04:00:00-03:00",
        "2027-01-11T04:00:00-03:00",
        "vencido",
    ]


async def test_o_pedido_do_visitante_e_o_mais_recente(
    api: Cliente, pool: Pool, relogio: Relogio
) -> None:
    await recomecar(pool, relogio())
    datas = {"chale": "maison", "entrada": "2027-04-05", "saida": "2027-04-08"}
    codigo = (await api.post("/api/v1/pedidos", json=datas | {"pessoas": 2})).json()["codigo"]

    pedidos = [item for item in await painel(api) if item["origem"] == "direta"]

    # O painel mostra o mais recente em cima.
    assert max(pedidos, key=lambda item: item["criadoEm"])["codigo"] == codigo


async def test_a_limpeza_traz_de_volta_os_precos_que_o_visitante_mudou(
    api: Cliente, pool: Pool, relogio: Relogio
) -> None:
    await recomecar(pool, relogio())
    exemplos = (await api.get("/api/v1/precos")).json()
    do_piemont = "/api/v1/admin/precos/piemont"

    noites = {"entrada": "2027-01-10", "saida": "2027-06-10", "preco": 5000}
    await api.put(f"{do_piemont}/noites", json=noites, headers=ANFITRIA)
    descontos = {"semana": 90, "ultimaHora": 90, "diasDaUltimaHora": 28}
    await api.put(f"{do_piemont}/descontos", json=descontos, headers=ANFITRIA)
    assert (await api.get("/api/v1/precos")).json() != exemplos
    await recomecar(pool, relogio())

    assert (await api.get("/api/v1/precos")).json() == exemplos
    assert [len(exemplos[chale]["noites"]) for chale in Chale] == [60, 60, 60]


# Das 21h à meia-noite, as agendas de exemplo já estão no dia seguinte, porque seguem o UTC.
@pytest.mark.parametrize("dias_a_frente", [0, 1])
def test_nenhum_exemplo_cai_em_cima_das_agendas(dias_a_frente: int) -> None:
    hoje = date(2027, 1, 10)
    das_agendas = [
        Exemplo(Chale(caminho.split("/")[1]), dias + dias_a_frente, noites)
        for caminho, (_, eventos) in AGENDAS.items()
        for dias, noites, _ in eventos
    ]

    ocupadas = {(uma.chale, noite) for uma in das_agendas for noite in uma.estadia(hoje)}
    for exemplo in (*ESPERANDO_O_SINAL, *CONFIRMADOS, BLOQUEIO):
        assert ocupadas.isdisjoint((exemplo.chale, noite) for noite in exemplo.estadia(hoje))


@pytest.mark.parametrize(
    ("agora", "limpeza"),
    [
        (datetime(2027, 1, 10, 3, 59, tzinfo=FUSO), datetime(2027, 1, 10, 4, tzinfo=FUSO)),
        (datetime(2027, 1, 10, 4, 0, tzinfo=FUSO), datetime(2027, 1, 11, 4, tzinfo=FUSO)),
        (datetime(2027, 1, 31, 22, 0, tzinfo=FUSO), datetime(2027, 2, 1, 4, tzinfo=FUSO)),
    ],
)
def test_a_limpeza_acontece_as_quatro_da_manha(agora: datetime, limpeza: datetime) -> None:
    assert proxima_limpeza(agora) == limpeza


def test_se_recusa_a_rodar_em_um_banco_que_nao_e_o_da_demonstracao() -> None:
    resultado = subprocess.run(
        [sys.executable, "-X", "utf8", RAIZ / "scripts/demonstracao.py"],
        env={"DATABASE_URL": "postgresql://reservas:senha@banco-da-pousada/reservas"},
        capture_output=True,
        encoding="utf-8",
        timeout=30,
    )

    assert resultado.returncode == 1
    assert "apaga todos os pedidos" in resultado.stderr
