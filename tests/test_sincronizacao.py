import logging
from collections.abc import AsyncIterator
from datetime import date
from typing import Any

import httpx
import pytest

from reservas.config import Fonte
from reservas.db import Pool
from reservas.dominio.chales import Chale
from reservas.dominio.datas import Estadia
from reservas.dominio.precos import Cotacao
from reservas.repositorio import Repositorio
from reservas.sincronizacao import TAMANHO_MAXIMO, criar_cliente, sincronizar_tudo
from tests.conftest import FONTE_AIRBNB, FONTE_GOOGLE, Relogio

pytestmark = pytest.mark.anyio

FONTES = (FONTE_AIRBNB, FONTE_GOOGLE)
INICIO, FIM = date(2027, 1, 1), date(2028, 1, 1)


def ics(*eventos: tuple[str, str, str]) -> str:
    linhas = ["BEGIN:VCALENDAR", "PRODID:-//Teste//PT"]
    for uid, entrada, saida in eventos:
        linhas += [
            "BEGIN:VEVENT",
            f"UID:{uid}",
            f"DTSTART;VALUE=DATE:{entrada}",
            f"DTEND;VALUE=DATE:{saida}",
            "END:VEVENT",
        ]
    return "\r\n".join([*linhas, "END:VCALENDAR", ""])


class Agendas:
    """Faz o papel dos servidores do Airbnb e do Google."""

    def __init__(self) -> None:
        self.respostas: dict[str, tuple[int, str] | Exception] = {
            fonte.url: (200, ics()) for fonte in FONTES
        }

    def publicar(self, fonte: Fonte, *eventos: tuple[str, str, str]) -> None:
        self.respostas[fonte.url] = (200, ics(*eventos))

    def __call__(self, requisicao: httpx.Request) -> httpx.Response:
        resposta = self.respostas[str(requisicao.url)]
        if isinstance(resposta, Exception):
            raise resposta
        status, corpo = resposta
        return httpx.Response(status, text=corpo)


@pytest.fixture
def agendas() -> Agendas:
    return Agendas()


@pytest.fixture
def repositorio(pool: Pool, relogio: Relogio) -> Repositorio:
    return Repositorio(pool, relogio, FONTES)


@pytest.fixture
async def cliente(agendas: Agendas) -> AsyncIterator[httpx.AsyncClient]:
    async with criar_cliente(httpx.MockTransport(agendas)) as cliente:
        yield cliente


async def linhas(pool: Pool, consulta: Any) -> list[tuple[Any, ...]]:
    async with pool.connection() as conexao:
        return await (await conexao.execute(consulta)).fetchall()


async def test_repetir_a_sincronizacao_nao_muda_nenhuma_reserva(
    pool: Pool,
    relogio: Relogio,
    agendas: Agendas,
    repositorio: Repositorio,
    cliente: httpx.AsyncClient,
) -> None:
    agendas.publicar(FONTE_AIRBNB, ("a", "20270115", "20270118"), ("b", "20270201", "20270203"))
    await sincronizar_tudo(cliente, repositorio, FONTES)
    antes = await linhas(pool, "SELECT * FROM ocupacoes ORDER BY id")

    relogio.avancar(minutes=15)
    await sincronizar_tudo(cliente, repositorio, FONTES)

    assert len(antes) == 2
    assert await linhas(pool, "SELECT * FROM ocupacoes ORDER BY id") == antes
    assert {s.sincronizada_em for s in await repositorio.situacao_das_fontes()} == {relogio.agora}


async def test_banco_acompanha_cancelamento_e_mudanca_de_datas(
    agendas: Agendas, repositorio: Repositorio, cliente: httpx.AsyncClient
) -> None:
    agendas.publicar(
        FONTE_AIRBNB, ("sai", "20270115", "20270118"), ("muda", "20270201", "20270203")
    )
    await sincronizar_tudo(cliente, repositorio, FONTES)

    agendas.publicar(FONTE_AIRBNB, ("muda", "20270202", "20270206"))
    await sincronizar_tudo(cliente, repositorio, FONTES)
    assert await repositorio.periodos_ocupados(Chale.MAISON, INICIO, FIM) == [
        (date(2027, 2, 2), date(2027, 2, 6))
    ]

    agendas.publicar(FONTE_AIRBNB, ("sai", "20270115", "20270118"))
    await sincronizar_tudo(cliente, repositorio, FONTES)
    assert await repositorio.periodos_ocupados(Chale.MAISON, INICIO, FIM) == [
        (date(2027, 1, 15), date(2027, 1, 18))
    ]


async def test_estadia_que_ja_terminou_continua_confirmada_quando_some_da_agenda(
    pool: Pool, agendas: Agendas, repositorio: Repositorio, cliente: httpx.AsyncClient
) -> None:
    agendas.publicar(FONTE_AIRBNB, ("passada", "20270105", "20270110"))
    await sincronizar_tudo(cliente, repositorio, FONTES)

    agendas.publicar(FONTE_AIRBNB)
    await sincronizar_tudo(cliente, repositorio, FONTES)

    assert await linhas(pool, "SELECT uid_externo, estado FROM ocupacoes") == [
        ("passada", "confirmada")
    ]


@pytest.mark.parametrize(
    ("resposta", "motivo"),
    [
        ((500, "erro"), "HTTP 500"),
        ((404, "não existe"), "HTTP 404"),
        ((200, ics(("a", "20270115", "20270118"))[:60]), "não é um calendário"),
        ((200, "<html>Entre na sua conta</html>"), "não é um calendário"),
        ((200, ics() + " " * TAMANHO_MAXIMO), "grande demais"),
        (httpx.ConnectTimeout(f"tempo esgotado em {FONTE_AIRBNB.url}"), "ConnectTimeout"),
        (httpx.ConnectError(f"não conectou em {FONTE_AIRBNB.url}"), "ConnectError"),
    ],
    ids=["500", "404", "cortado", "pagina-de-login", "enorme", "lento", "fora-do-ar"],
)
async def test_falha_na_agenda_preserva_as_reservas_e_nao_vaza_o_link(
    pool: Pool,
    agendas: Agendas,
    repositorio: Repositorio,
    cliente: httpx.AsyncClient,
    relogio: Relogio,
    caplog: pytest.LogCaptureFixture,
    resposta: tuple[int, str] | Exception,
    motivo: str,
) -> None:
    agendas.publicar(FONTE_AIRBNB, ("a", "20270115", "20270118"))
    await sincronizar_tudo(cliente, repositorio, FONTES)
    antes = await linhas(pool, "SELECT * FROM ocupacoes")
    ultima_boa = relogio()

    relogio.avancar(minutes=15)
    agendas.respostas[FONTE_AIRBNB.url] = resposta
    with caplog.at_level(logging.INFO, logger="reservas"):
        await sincronizar_tudo(cliente, repositorio, FONTES)

    assert await linhas(pool, "SELECT * FROM ocupacoes") == antes
    airbnb, google = await repositorio.situacao_das_fontes()
    assert (airbnb.sincronizada_em, google.sincronizada_em) == (ultima_boa, relogio())
    ((erro,),) = await linhas(
        pool, "SELECT ultimo_erro FROM fontes_calendario WHERE origem = 'airbnb'"
    )
    assert motivo in erro
    do_projeto = [r.getMessage() for r in caplog.records if r.name.startswith("reservas")]
    assert any(motivo in mensagem for mensagem in do_projeto)
    assert "SEGREDO" not in erro + "".join(do_projeto)


async def test_agenda_que_falha_desde_o_inicio_nunca_conta_como_sincronizada(
    agendas: Agendas, repositorio: Repositorio, cliente: httpx.AsyncClient
) -> None:
    agendas.respostas[FONTE_AIRBNB.url] = (500, "erro")

    await sincronizar_tudo(cliente, repositorio, FONTES)

    airbnb, _ = await repositorio.situacao_das_fontes()
    assert airbnb.sincronizada_em is None


async def test_agenda_que_quebra_nao_impede_a_outra(
    agendas: Agendas, repositorio: Repositorio, cliente: httpx.AsyncClient
) -> None:
    uid_que_o_postgres_recusa = "nulo\x00"
    agendas.publicar(FONTE_AIRBNB, (uid_que_o_postgres_recusa, "20270115", "20270118"))
    agendas.publicar(FONTE_GOOGLE, ("g", "20270201", "20270203"))

    await sincronizar_tudo(cliente, repositorio, FONTES)

    assert await repositorio.periodos_ocupados(Chale.MAISON, INICIO, FIM) == [
        (date(2027, 2, 1), date(2027, 2, 3))
    ]


async def test_mesma_estadia_nas_duas_agendas_e_em_reserva_direta_vira_um_periodo_so(
    agendas: Agendas, repositorio: Repositorio, cliente: httpx.AsyncClient
) -> None:
    pedido = await repositorio.criar_pedido(
        Chale.MAISON,
        Estadia(date(2027, 1, 15), date(2027, 1, 18)),
        2,
        Cotacao((), None, 0, 1200_00, 600_00),
    )
    await repositorio.confirmar(pedido.codigo)
    agendas.publicar(FONTE_GOOGLE, ("g", "20270115", "20270118"))
    agendas.publicar(FONTE_AIRBNB, ("a", "20270115", "20270118"), ("b", "20270118", "20270120"))

    await sincronizar_tudo(cliente, repositorio, FONTES)

    assert await repositorio.periodos_ocupados(Chale.MAISON, INICIO, FIM) == [
        (date(2027, 1, 15), date(2027, 1, 20))
    ]


async def test_fonte_que_saiu_da_configuracao_deixa_de_ocupar(
    pool: Pool,
    relogio: Relogio,
    agendas: Agendas,
    repositorio: Repositorio,
    cliente: httpx.AsyncClient,
) -> None:
    agendas.publicar(FONTE_GOOGLE, ("g", "20270115", "20270118"))
    await sincronizar_tudo(cliente, repositorio, FONTES)
    assert await repositorio.periodos_ocupados(Chale.MAISON, INICIO, FIM)

    sem_google = Repositorio(pool, relogio, [FONTE_AIRBNB])

    assert await sem_google.periodos_ocupados(Chale.MAISON, INICIO, FIM) == []
