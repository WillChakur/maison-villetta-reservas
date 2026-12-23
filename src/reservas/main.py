import asyncio
import logging
import os
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from psycopg import OperationalError
from starlette.datastructures import MutableHeaders
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from reservas.api.esquemas import Erro
from reservas.api.rotas import ErroDaApi, Servicos, da_anfitria, publicas
from reservas.config import TABELA_DE_PRECOS, Config, Fonte
from reservas.db import aplicar_esquema, criar_pool
from reservas.dominio.datas import Relogio, agora
from reservas.dominio.pedidos import RegraViolada
from reservas.dominio.precos import carregar_tabela
from reservas.limites import LimitePorVisitante
from reservas.repositorio import (
    DatasOcupadas,
    PedidoCancelado,
    PedidoNaoEncontrado,
    Repositorio,
)
from reservas.sincronizacao import criar_cliente, sincronizar_tudo

SEGUNDOS_ENTRE_SINCRONIZACOES = 15 * 60
PEDIDOS_POR_VISITANTE = 10
SENHAS_POR_VISITANTE = 5
JANELA_DO_LIMITE = 15 * 60

CABECALHOS = {
    "X-Content-Type-Options": "nosniff",
    "X-Robots-Tag": "noindex",
    "Cache-Control": "no-store",
}

registro = logging.getLogger(__name__)


class CabecalhosPadrao:
    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        async def enviar(mensagem: Message) -> None:
            if mensagem["type"] == "http.response.start":
                MutableHeaders(scope=mensagem).update(CABECALHOS)
            await send(mensagem)

        await self._app(scope, receive, enviar)


def iniciar() -> FastAPI:
    """Ponto de entrada do servidor: uvicorn --factory reservas.main:iniciar"""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    # Em INFO o httpx escreve no log o endereço de cada agenda, com o token.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    return criar_app(Config.do_ambiente(os.environ))


def criar_app(
    config: Config,
    relogio: Relogio = agora,
    transporte: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    @asynccontextmanager
    async def ciclo_de_vida(app: FastAPI) -> AsyncIterator[None]:
        async with criar_pool(config.url_do_banco) as pool, criar_cliente(transporte) as cliente:
            await aplicar_esquema(pool)
            repositorio = Repositorio(pool, relogio, config.fontes)
            app.state.servicos = Servicos(
                config=config,
                repositorio=repositorio,
                tabela=carregar_tabela(TABELA_DE_PRECOS),
                limite_de_pedidos=LimitePorVisitante(PEDIDOS_POR_VISITANTE, JANELA_DO_LIMITE),
                limite_de_senhas=LimitePorVisitante(SENHAS_POR_VISITANTE, JANELA_DO_LIMITE),
                relogio=relogio,
            )
            sincronizacao = asyncio.create_task(
                _sincronizar_sempre(cliente, repositorio, config.fontes)
            )
            try:
                yield
            finally:
                sincronizacao.cancel()
                await asyncio.gather(sincronizacao, return_exceptions=True)

    app = FastAPI(
        title="API de reservas da Maison & Villetta",
        version="1.0.0",
        description="Disponibilidade, cotação e pré-reserva dos três chalés, "
        "em sincronia com o Airbnb, o Booking e o Google Agenda.",
        lifespan=ciclo_de_vida,
        redoc_url=None,
    )
    app.include_router(publicas)
    app.include_router(da_anfitria)
    app.add_api_route("/", lambda: RedirectResponse("/docs"), include_in_schema=False)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.origens_permitidas,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )
    app.add_middleware(CabecalhosPadrao)
    _tratar_erros(app)
    return app


async def _sincronizar_sempre(
    cliente: httpx.AsyncClient, repositorio: Repositorio, fontes: Sequence[Fonte]
) -> None:
    while True:
        await sincronizar_tudo(cliente, repositorio, fontes)
        await asyncio.sleep(SEGUNDOS_ENTRE_SINCRONIZACOES)


def _tratar_erros(app: FastAPI) -> None:
    def responder(
        status: int, codigo: str, mensagem: str, cabecalhos: dict[str, str] | None = None
    ) -> JSONResponse:
        return JSONResponse(Erro(codigo=codigo, mensagem=mensagem).model_dump(), status, cabecalhos)

    @app.exception_handler(ErroDaApi)
    async def erro_da_api(_: Request, erro: ErroDaApi) -> JSONResponse:
        return responder(erro.status, erro.codigo, erro.mensagem, erro.cabecalhos)

    @app.exception_handler(RegraViolada)
    async def regra_violada(_: Request, erro: RegraViolada) -> JSONResponse:
        return responder(422, erro.codigo, erro.mensagem)

    @app.exception_handler(DatasOcupadas)
    async def datas_ocupadas(_: Request, __: DatasOcupadas) -> JSONResponse:
        return responder(
            409,
            "datas_ocupadas",
            "Uma ou mais noites acabaram de ficar indisponíveis. Escolha outras datas.",
        )

    @app.exception_handler(PedidoCancelado)
    async def pedido_cancelado(_: Request, __: PedidoCancelado) -> JSONResponse:
        return responder(
            409, "pedido_cancelado", "Este pedido foi cancelado. O hóspede precisa fazer outro."
        )

    @app.exception_handler(PedidoNaoEncontrado)
    async def pedido_nao_encontrado(_: Request, __: PedidoNaoEncontrado) -> JSONResponse:
        return responder(404, "pedido_nao_encontrado", "Não há pedido com este código.")

    @app.exception_handler(RequestValidationError)
    async def campos_invalidos(_: Request, erro: RequestValidationError) -> JSONResponse:
        campos = [e["loc"][-1] for e in erro.errors() if len(e["loc"]) > 1]
        nomes = list(dict.fromkeys(campo for campo in campos if isinstance(campo, str)))
        if "chale" in nomes:
            return responder(400, "chale_desconhecido", "Chalé desconhecido.")
        if nomes:
            return responder(422, "campos_invalidos", f"Confira os campos: {', '.join(nomes)}.")
        return responder(422, "json_invalido", "O corpo da requisição precisa ser um JSON.")

    @app.exception_handler(OperationalError)
    async def banco_fora_do_ar(_: Request, erro: OperationalError) -> JSONResponse:
        registro.error("banco indisponível: %s", type(erro).__name__)
        return responder(503, "banco_indisponivel", "O sistema de reservas não respondeu agora.")

    @app.exception_handler(HTTPException)
    async def erro_http(_: Request, erro: HTTPException) -> JSONResponse:
        codigo = {404: "nao_encontrado", 405: "metodo_nao_permitido"}.get(
            erro.status_code, "erro_http"
        )
        mensagem = {404: "Endereço não encontrado.", 405: "Método não permitido."}.get(
            erro.status_code, str(erro.detail)
        )
        return responder(erro.status_code, codigo, mensagem, dict(erro.headers or {}))

    @app.exception_handler(Exception)
    async def erro_inesperado(_: Request, __: Exception) -> JSONResponse:
        # O Starlette responde a esta exceção por fora do CabecalhosPadrao.
        return responder(500, "erro_interno", "Algo deu errado aqui dentro.", CABECALHOS)
