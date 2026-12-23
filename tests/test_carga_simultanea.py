"""Muita gente pedindo as mesmas noites no mesmo instante."""

import asyncio
from collections import Counter
from collections.abc import AsyncIterator
from datetime import date, timedelta

import pytest
from fastapi import FastAPI

from reservas.config import Config
from reservas.db import Pool
from reservas.main import criar_app
from tests.conftest import Relogio, cliente_de
from tests.test_api import ANFITRIA

pytestmark = pytest.mark.anyio

VISITANTES = 50
DISPUTAS = 20


@pytest.fixture
async def app(pool: Pool, config: Config, relogio: Relogio) -> AsyncIterator[FastAPI]:
    app = criar_app(config, relogio)
    async with app.router.lifespan_context(app):
        yield app


async def disputar(app: FastAPI, semana: int, chales: list[str]) -> Counter[int]:
    """Cada pedido sai de um endereço diferente, como visitantes de verdade."""
    entrada = date(2027, 3, 1) + timedelta(weeks=semana)
    estadia = {"entrada": f"{entrada}", "saida": f"{entrada + timedelta(days=3)}", "pessoas": 2}
    respostas = await asyncio.gather(
        *(
            cliente_de(app, f"10.0.{semana}.{n}").post(
                "/api/v1/pedidos", json={"chale": chale} | estadia
            )
            for n, chale in enumerate(chales)
        )
    )
    return Counter(resposta.status_code for resposta in respostas)


async def pre_reservas(pool: Pool) -> int:
    async with pool.connection() as conexao:
        cursor = await conexao.execute(
            "SELECT count(*) FROM ocupacoes WHERE estado = 'aguardando_sinal'"
        )
        linha = await cursor.fetchone()
    assert linha
    return int(linha[0])


async def test_50_pedidos_pelas_mesmas_noites_so_um_consegue(app: FastAPI, pool: Pool) -> None:
    """São várias disputas porque o deadlock que a trava evita só aparece em algumas."""
    for semana in range(DISPUTAS):
        respostas = await disputar(app, semana, ["maison"] * VISITANTES)
        assert respostas == {201: 1, 409: VISITANTES - 1}, f"disputa {semana}"

    assert await pre_reservas(pool) == DISPUTAS


async def test_controle_metade_em_outro_chale_da_dois_vencedores(app: FastAPI, pool: Pool) -> None:
    respostas = await disputar(app, 0, ["maison", "villetta"] * (VISITANTES // 2))

    assert respostas == {201: 2, 409: VISITANTES - 2}
    assert await pre_reservas(pool) == 2


async def test_bloqueios_e_pedidos_no_mesmo_instante_so_um_consegue(app: FastAPI) -> None:
    periodo = {"chale": "maison", "entrada": "2027-03-01", "saida": "2027-03-04"}

    respostas = await asyncio.gather(
        *(
            cliente_de(app, f"10.0.0.{n}").post("/api/v1/pedidos", json=periodo | {"pessoas": 2})
            for n in range(VISITANTES // 2)
        ),
        *(
            cliente_de(app).post("/api/v1/admin/bloqueios", json=periodo, headers=ANFITRIA)
            for _ in range(VISITANTES // 2)
        ),
    )

    assert Counter(r.status_code for r in respostas) == {201: 1, 409: VISITANTES - 1}
