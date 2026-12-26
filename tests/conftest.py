"""Os testes usam um PostgreSQL de verdade, em um banco criado e apagado a cada execução."""

import asyncio
import os
import secrets
import sys
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import datetime, timedelta
from typing import Any

import httpx
import psycopg
import pytest
from fastapi import FastAPI
from psycopg import sql
from psycopg.conninfo import make_conninfo

from reservas.config import Config, Fonte
from reservas.db import Pool, aplicar_esquema, criar_pool
from reservas.dominio.chales import Chale
from reservas.dominio.datas import FUSO
from reservas.dominio.pedidos import Origem
from reservas.main import criar_app
from reservas.sessao import abrir_sessao, resumir_senha

SERVIDOR = os.environ.get(
    "TEST_DATABASE_URL", "postgresql://reservas:local@127.0.0.1:5432/postgres"
)
SENHA = "senha da anfitriã"
RESUMO_DA_SENHA = resumir_senha(SENHA)
TOKEN_ICS = "token-do-calendario"
TOKEN_DO_APP = "token-do-app"
FONTE_AIRBNB = Fonte(Chale.MAISON, Origem.AIRBNB, "https://airbnb.test/maison.ics?t=SEGREDO")
FONTE_BOOKING = Fonte(Chale.MAISON, Origem.BOOKING, "https://booking.test/maison.ics?t=SEGREDO")
FONTE_GOOGLE = Fonte(Chale.MAISON, Origem.GOOGLE, "https://google.test/maison.ics?t=SEGREDO")


# Aberta em março, para continuar valendo nos testes que avançam o relógio alguns dias.
ANFITRIA = {"Cookie": f"sessao={abrir_sessao(RESUMO_DA_SENHA, datetime(2027, 3, 1, tzinfo=FUSO))}"}

DO_APP = {"Authorization": f"Bearer {TOKEN_DO_APP}"}


class Relogio:
    """Começa em 10/01/2027, um domingo, e só anda quando o teste manda."""

    def __init__(self) -> None:
        self.agora = datetime(2027, 1, 10, 12, 0, tzinfo=FUSO)

    def __call__(self) -> datetime:
        return self.agora

    def avancar(self, **tempo: float) -> None:
        self.agora += timedelta(**tempo)


@pytest.fixture(scope="session")
def anyio_backend() -> Any:
    # O psycopg assíncrono não funciona no laço de eventos padrão do Windows.
    if sys.platform == "win32":
        return "asyncio", {"loop_factory": asyncio.SelectorEventLoop}
    return "asyncio"


@pytest.fixture(scope="session")
def banco() -> Iterator[str]:
    nome = sql.Identifier(f"teste_{secrets.token_hex(4)}")
    with psycopg.connect(SERVIDOR, autocommit=True) as conexao:
        conexao.execute(sql.SQL("CREATE DATABASE {}").format(nome))
        yield make_conninfo(SERVIDOR, dbname=nome.as_string().strip('"'))
        conexao.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(nome))


@pytest.fixture(scope="session")
async def pool_da_sessao(banco: str, anyio_backend: Any) -> AsyncIterator[Pool]:
    async with criar_pool(banco) as pool:
        await aplicar_esquema(pool)
        yield pool


@pytest.fixture
async def pool(pool_da_sessao: Pool) -> Pool:
    async with pool_da_sessao.connection() as conexao:
        await conexao.execute("TRUNCATE ocupacoes, fontes_calendario, precos_das_noites, descontos")
    return pool_da_sessao


@pytest.fixture
def relogio() -> Relogio:
    return Relogio()


@pytest.fixture
def config(banco: str) -> Config:
    return Config(
        url_do_banco=banco,
        numero_do_whatsapp="5511900000000",
        resumo_da_senha=RESUMO_DA_SENHA,
        tokens_ics={chale: f"{TOKEN_ICS}-{chale}" for chale in Chale},
        token_do_app=TOKEN_DO_APP,
        origens_permitidas=("https://site.test",),
    )


type Cliente = httpx.AsyncClient
type AbrirApi = Callable[..., AbstractAsyncContextManager[Cliente]]


def cliente_de(app: FastAPI, ip: str = "203.0.113.1") -> Cliente:
    transporte = httpx.ASGITransport(app=app, client=(ip, 50_000), raise_app_exceptions=False)
    return httpx.AsyncClient(transport=transporte, base_url="https://api.test")


@pytest.fixture
def abrir_api(pool: Pool, relogio: Relogio) -> AbrirApi:
    """Liga a API com a configuração pedida. As agendas de fora respondem pelo transporte."""

    @asynccontextmanager
    async def abrir(
        config: Config, agendas: httpx.AsyncBaseTransport | None = None
    ) -> AsyncIterator[Cliente]:
        app = criar_app(config, relogio, agendas)
        async with app.router.lifespan_context(app), cliente_de(app) as cliente:
            yield cliente

    return abrir


@pytest.fixture
async def api(abrir_api: AbrirApi, config: Config) -> AsyncIterator[Cliente]:
    async with abrir_api(config) as cliente:
        yield cliente
