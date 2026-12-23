"""Traz as reservas do Airbnb, do Booking e do Google para o banco.

Uma rodada avulsa: python -m reservas.sincronizacao
"""

import asyncio
import logging
import os
from collections.abc import Sequence

import httpx

from reservas.config import Config, Fonte
from reservas.db import aplicar_esquema, criar_pool
from reservas.dominio.datas import agora
from reservas.dominio.ical import CalendarioInvalido, ler_calendario
from reservas.repositorio import Repositorio

TEMPO_LIMITE = 8
TAMANHO_MAXIMO = 5_000_000
AGENTE = "Mozilla/5.0 (compatible; MaisonVillettaAgenda/2.0; +https://maisonvilleta.com.br)"

registro = logging.getLogger(__name__)


class FalhaNaFonte(Exception):
    """O motivo vai para o banco e para o log, então nunca pode conter o link da agenda."""


def criar_cliente(transporte: httpx.AsyncBaseTransport | None = None) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=transporte,
        headers={"User-Agent": AGENTE},
        timeout=TEMPO_LIMITE,
        follow_redirects=True,
        max_redirects=3,
    )


async def baixar(cliente: httpx.AsyncClient, url: str) -> bytes:
    corpo = bytearray()
    try:
        async with asyncio.timeout(TEMPO_LIMITE), cliente.stream("GET", url) as resposta:
            if not resposta.is_success:
                raise FalhaNaFonte(f"HTTP {resposta.status_code}")
            async for pedaco in resposta.aiter_bytes():
                corpo += pedaco
                if len(corpo) > TAMANHO_MAXIMO:
                    raise FalhaNaFonte("calendário grande demais")
    except (httpx.HTTPError, httpx.InvalidURL, TimeoutError) as erro:
        # A mensagem original do httpx traz o endereço completo, com o token.
        raise FalhaNaFonte(type(erro).__name__) from None
    return bytes(corpo)


async def sincronizar_fonte(
    cliente: httpx.AsyncClient, repositorio: Repositorio, fonte: Fonte
) -> None:
    try:
        eventos = ler_calendario(await baixar(cliente, fonte.url))
    except (FalhaNaFonte, CalendarioInvalido) as falha:
        registro.warning("%s/%s: sincronização falhou: %s", fonte.chale, fonte.origem, falha)
        await repositorio.gravar_falha(fonte, str(falha))
        return
    await repositorio.gravar_calendario(fonte, eventos)
    registro.info("%s/%s: %d reservas", fonte.chale, fonte.origem, len(eventos))


async def sincronizar_tudo(
    cliente: httpx.AsyncClient, repositorio: Repositorio, fontes: Sequence[Fonte]
) -> None:
    """Uma rodada. O erro inesperado de uma fonte não interrompe as outras."""
    resultados = await asyncio.gather(
        *(sincronizar_fonte(cliente, repositorio, fonte) for fonte in fontes),
        return_exceptions=True,
    )
    for fonte, resultado in zip(fontes, resultados, strict=True):
        if isinstance(resultado, Exception):
            registro.error("%s/%s: erro inesperado", fonte.chale, fonte.origem, exc_info=resultado)


async def _rodada_avulsa() -> None:
    config = Config.do_ambiente(os.environ)
    async with criar_pool(config.url_do_banco) as pool, criar_cliente() as cliente:
        await aplicar_esquema(pool)
        await sincronizar_tudo(cliente, Repositorio(pool, agora, config.fontes), config.fontes)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    asyncio.run(_rodada_avulsa())
