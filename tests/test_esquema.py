"""O que o banco garante sozinho, mesmo se o código da API errar."""

import asyncio
import itertools
import secrets
from collections.abc import Iterator
from typing import Any

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo
from psycopg.errors import CheckViolation, ExclusionViolation

from reservas.config import PASTA_SQL
from reservas.db import Pool, aplicar_esquema, criar_pool
from tests.conftest import SERVIDOR

pytestmark = pytest.mark.anyio

_numeros = itertools.count()

SEM_HOSPEDE = {"pessoas": None, "total": None}
ANOTADA = {"origem": "direta", **SEM_HOSPEDE}
BLOQUEIO = {"origem": "bloqueio", **SEM_HOSPEDE}


async def inserir(pool: Pool, chale: str, entrada: str, saida: str, **colunas: Any) -> None:
    valores = {
        "chale": chale,
        "origem": "direta",
        "estado": "confirmada",
        "entrada": entrada,
        "saida": saida,
        "uid": None,
        "codigo": f"MV-{next(_numeros)}",
        "pessoas": 2,
        "total": 1200_00,
        "expira_em": None,
    } | colunas
    async with pool.connection() as conexao:
        await conexao.execute(
            """
            INSERT INTO ocupacoes (chale, origem, estado, estadia, uid_externo, codigo_pedido,
                pessoas, total_centavos, criado_em, atualizado_em, expira_em)
            VALUES (%(chale)s, %(origem)s, %(estado)s, daterange(%(entrada)s, %(saida)s), %(uid)s,
                %(codigo)s, %(pessoas)s, %(total)s, now(), now(), %(expira_em)s)
            """,
            valores,
        )


async def test_saida_e_entrada_no_mesmo_dia_nao_se_sobrepoem(pool: Pool) -> None:
    await inserir(pool, "maison", "2027-01-15", "2027-01-17")
    await inserir(pool, "maison", "2027-01-17", "2027-01-19")


async def test_a_mesma_estadia_cabe_em_chales_diferentes(pool: Pool) -> None:
    await inserir(pool, "maison", "2027-01-15", "2027-01-18")
    await inserir(pool, "villetta", "2027-01-15", "2027-01-18")


@pytest.mark.parametrize("estado", ["cancelada", "expirada"])
async def test_reserva_encerrada_nao_segura_as_datas(pool: Pool, estado: str) -> None:
    await inserir(pool, "maison", "2027-01-15", "2027-01-18", estado=estado)
    await inserir(pool, "maison", "2027-01-15", "2027-01-18")


@pytest.mark.parametrize(
    ("entrada", "saida"),
    [
        ("2027-01-15", "2027-01-18"),
        ("2027-01-14", "2027-01-16"),
        ("2027-01-17", "2027-01-20"),
        ("2027-01-16", "2027-01-17"),
        ("2027-01-10", "2027-01-25"),
    ],
    ids=["igual", "pega-o-comeco", "pega-o-fim", "por-dentro", "por-fora"],
)
async def test_duas_reservas_diretas_nunca_dividem_uma_noite(
    pool: Pool, entrada: str, saida: str
) -> None:
    await inserir(pool, "maison", "2027-01-15", "2027-01-18")

    with pytest.raises(ExclusionViolation):
        await inserir(pool, "maison", entrada, saida)


@pytest.mark.parametrize(
    ("primeira", "segunda"),
    [({}, BLOQUEIO), (BLOQUEIO, {}), (BLOQUEIO, BLOQUEIO)],
    ids=["bloqueio-sobre-reserva", "reserva-sobre-bloqueio", "bloqueio-sobre-bloqueio"],
)
async def test_bloqueio_nunca_divide_uma_noite(
    pool: Pool, primeira: dict[str, Any], segunda: dict[str, Any]
) -> None:
    await inserir(pool, "maison", "2027-01-15", "2027-01-18", **primeira)

    with pytest.raises(ExclusionViolation):
        await inserir(pool, "maison", "2027-01-17", "2027-01-20", **segunda)


async def test_a_mesma_estadia_pode_estar_na_api_no_google_e_no_airbnb(pool: Pool) -> None:
    externa = {"codigo": None, **SEM_HOSPEDE}
    await inserir(pool, "maison", "2027-01-15", "2027-01-18")
    await inserir(pool, "maison", "2027-01-15", "2027-01-18", origem="google", uid="1", **externa)
    await inserir(pool, "maison", "2027-01-15", "2027-01-18", origem="airbnb", uid="1", **externa)


@pytest.mark.parametrize(
    "colunas",
    [
        {"pessoas": None},
        {"pessoas": 3},
        {"total": None},
        {"total": 0},
        {"codigo": None},
        {"estado": "aguardando_sinal"},
        {"expira_em": "2027-01-10T12:30:00-03:00"},
        {"origem": "airbnb"},
        {"entrada": None},
        {"saida": "2027-01-15"},
    ],
    ids=lambda colunas: "-".join(f"{nome}-{valor}" for nome, valor in colunas.items()),
)
async def test_reserva_direta_incompleta_ou_incoerente_e_recusada(
    pool: Pool, colunas: dict[str, Any]
) -> None:
    with pytest.raises(CheckViolation):
        await inserir(
            pool, "maison", **({"entrada": "2027-01-15", "saida": "2027-01-18"} | colunas)
        )


@pytest.mark.parametrize(
    "colunas",
    [
        {"pessoas": 2},
        {"total": 1200_00},
        {"codigo": None},
        {"uid": "1"},
        {"estado": "aguardando_sinal", "expira_em": "2027-01-10T12:30:00-03:00"},
        {"estado": "expirada"},
    ],
    ids=lambda colunas: "-".join(colunas),
)
async def test_bloqueio_so_tem_codigo_e_datas(pool: Pool, colunas: dict[str, Any]) -> None:
    with pytest.raises(CheckViolation):
        await inserir(pool, "maison", "2027-01-15", "2027-01-18", **(BLOQUEIO | colunas))


@pytest.mark.parametrize("estado", ["confirmada", "cancelada"])
async def test_a_reserva_anotada_dispensa_pessoas_e_preco(pool: Pool, estado: str) -> None:
    await inserir(pool, "maison", "2027-01-15", "2027-01-18", **ANOTADA, estado=estado)


@pytest.mark.parametrize(
    "colunas",
    [
        {"estado": "aguardando_sinal", "expira_em": "2027-01-10T12:30:00-03:00"},
        {"estado": "expirada"},
        {"codigo": None},
        {"uid": "1"},
    ],
    ids=lambda colunas: "-".join(colunas),
)
async def test_so_a_reserva_ja_fechada_dispensa_pessoas_e_preco(
    pool: Pool, colunas: dict[str, Any]
) -> None:
    with pytest.raises(CheckViolation):
        await inserir(pool, "maison", "2027-01-15", "2027-01-18", **(ANOTADA | colunas))


async def test_reserva_direta_e_bloqueio_nao_sao_fontes_de_calendario(pool: Pool) -> None:
    async with pool.connection() as conexao:
        for origem in ("direta", "bloqueio"):
            with pytest.raises(CheckViolation):
                await conexao.execute(
                    "INSERT INTO fontes_calendario (chale, origem, ultima_tentativa) "
                    "VALUES ('maison', %s, now())",
                    [origem],
                )


async def test_o_esquema_pode_ser_aplicado_de_novo_por_varias_instancias(pool: Pool) -> None:
    await inserir(pool, "maison", "2027-01-15", "2027-01-18")
    await inserir(pool, "villetta", "2027-01-15", "2027-01-18", **ANOTADA)

    await asyncio.gather(*(aplicar_esquema(pool) for _ in range(5)))

    async with pool.connection() as conexao:
        cursor = await conexao.execute("SELECT count(*) FROM ocupacoes")
        assert await cursor.fetchone() == (2,)


@pytest.fixture
def banco_antigo() -> Iterator[str]:
    """Como o banco que já está no ar, criado quando só existia o 001."""
    nome = sql.Identifier(f"teste_{secrets.token_hex(4)}")
    url = make_conninfo(SERVIDOR, dbname=nome.as_string().strip('"'))
    with psycopg.connect(SERVIDOR, autocommit=True) as servidor:
        servidor.execute(sql.SQL("CREATE DATABASE {}").format(nome))
        with psycopg.connect(url, autocommit=True) as conexao:
            conexao.execute((PASTA_SQL / "001_esquema.sql").read_bytes())
        yield url
        servidor.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(nome))


async def test_banco_antigo_passa_a_aceitar_o_booking_e_a_reserva_anotada(
    banco_antigo: str,
) -> None:
    async with criar_pool(banco_antigo) as pool:
        await inserir(pool, "piemont", "2027-01-15", "2027-01-18")
        await inserir(pool, "piemont", "2027-01-18", "2027-01-20", **BLOQUEIO)

        await aplicar_esquema(pool)

        async with pool.connection() as conexao:
            await conexao.execute(
                "INSERT INTO fontes_calendario (chale, origem, ultima_tentativa) "
                "VALUES ('maison', 'booking', now())"
            )
        externa = {"origem": "booking", "uid": "1", "codigo": None, **SEM_HOSPEDE}
        await inserir(pool, "maison", "2027-01-15", "2027-01-18", **externa)
        await inserir(pool, "villetta", "2027-01-15", "2027-01-18", **ANOTADA)
