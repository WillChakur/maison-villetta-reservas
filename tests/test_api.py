import asyncio
import dataclasses
import secrets
from collections.abc import Awaitable, Callable, Iterator
from datetime import date, timedelta
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo

from reservas.config import Config, Fonte
from reservas.db import Pool
from reservas.dominio.chales import Chale
from reservas.dominio.datas import Estadia
from reservas.dominio.ical import EventoExterno, ler_calendario
from reservas.repositorio import Repositorio
from reservas.sessao import abrir_sessao, resumir_senha
from tests.conftest import (
    ANFITRIA,
    DO_APP,
    FONTE_AIRBNB,
    FONTE_BOOKING,
    FONTE_GOOGLE,
    RESUMO_DA_SENHA,
    SENHA,
    SERVIDOR,
    TOKEN_DO_APP,
    TOKEN_ICS,
    AbrirApi,
    Cliente,
    Relogio,
)

pytestmark = pytest.mark.anyio

CALENDARIO_MAISON = f"/calendarios/maison/{TOKEN_ICS}-maison.ics"

type Marcar = Callable[..., Awaitable[httpx.Response]]


def estadia(entrada: str = "2027-01-15", saida: str = "2027-01-18") -> dict[str, Any]:
    return {"chale": "maison", "entrada": entrada, "saida": saida}


async def pedir(api: Cliente, **mudancas: Any) -> httpx.Response:
    return await api.post("/api/v1/pedidos", json=estadia() | {"pessoas": 2} | mudancas)


async def administrar(api: Cliente, codigo: str, acao: str) -> httpx.Response:
    return await api.post(f"/api/v1/admin/pedidos/{codigo}/{acao}", headers=ANFITRIA)


async def bloquear(api: Cliente, **mudancas: Any) -> httpx.Response:
    return await api.post("/api/v1/admin/bloqueios", json=estadia() | mudancas, headers=ANFITRIA)


async def anotar(api: Cliente, **mudancas: Any) -> httpx.Response:
    return await api.post("/api/v1/admin/reservas", json=estadia() | mudancas, headers=ANFITRIA)


async def entrar(api: Cliente, senha: str = SENHA) -> httpx.Response:
    return await api.post("/api/v1/admin/sessao", json={"senha": senha})


async def listar(api: Cliente) -> list[dict[str, Any]]:
    resposta = await api.get("/api/v1/admin/pedidos", headers=ANFITRIA)
    assert resposta.status_code == 200
    lista: list[dict[str, Any]] = resposta.json()
    return lista


async def ocupado(api: Cliente, chale: str = "maison") -> list[list[str]]:
    corpo = (await api.get("/api/v1/disponibilidade", params={"chale": chale})).json()
    periodos: list[list[str]] = corpo.get("ocupado", [])
    return periodos


async def ocupacoes(api: Cliente, desde: str = "2027-01-10") -> dict[str, Any]:
    resposta = await api.get("/api/v1/ocupacoes", params={"desde": desde}, headers=DO_APP)
    assert resposta.status_code == 200
    corpo: dict[str, Any] = resposta.json()
    return corpo


def sem_agendas() -> httpx.MockTransport:
    return httpx.MockTransport(lambda _: httpx.Response(500))


@pytest.fixture
def com_airbnb(config: Config) -> Config:
    return dataclasses.replace(config, fontes=(FONTE_AIRBNB, FONTE_GOOGLE))


@pytest.fixture
def importar(pool: Pool, relogio: Relogio) -> Any:
    repositorio = Repositorio(pool, relogio, (FONTE_AIRBNB, FONTE_GOOGLE))

    async def importar(*estadias: tuple[str, str]) -> None:
        eventos = [
            EventoExterno(f"e{n}", Estadia(date.fromisoformat(a), date.fromisoformat(b)))
            for n, (a, b) in enumerate(estadias)
        ]
        await repositorio.gravar_calendario(FONTE_AIRBNB, eventos)
        await repositorio.gravar_calendario(FONTE_GOOGLE, [])

    return importar


class TestDisponibilidade:
    async def test_chale_sem_agenda_ligada(self, api: Cliente) -> None:
        resposta = await api.get("/api/v1/disponibilidade?chale=maison")

        assert resposta.status_code == 200
        assert resposta.json() == {"chale": "maison", "agenda": False}

    async def test_une_noites_vizinhas_e_corta_nos_12_meses(
        self, abrir_api: AbrirApi, com_airbnb: Config, importar: Any
    ) -> None:
        await importar(
            ("2027-01-08", "2027-01-12"),
            ("2027-01-15", "2027-01-17"),
            ("2027-01-17", "2027-01-18"),
            ("2028-01-09", "2028-01-20"),
            ("2028-02-01", "2028-02-05"),
        )

        async with abrir_api(com_airbnb, sem_agendas()) as api:
            resposta = await api.get("/api/v1/disponibilidade?chale=maison")

        assert resposta.json() == {
            "chale": "maison",
            "agenda": True,
            "atualizadoEm": "2027-01-10T12:00:00-03:00",
            "ocupado": [
                ["2027-01-10", "2027-01-12"],
                ["2027-01-15", "2027-01-18"],
                ["2028-01-09", "2028-01-11"],
            ],
        }

    async def test_agenda_que_nunca_respondeu_da_503(
        self, abrir_api: AbrirApi, com_airbnb: Config
    ) -> None:
        async with abrir_api(com_airbnb, sem_agendas()) as api:
            respostas = [
                await api.get("/api/v1/disponibilidade?chale=maison"),
                await api.get("/api/v1/cotacao", params=estadia()),
                await pedir(api),
            ]
            outro_chale = await pedir(api, chale="villetta")

        assert [r.status_code for r in respostas] == [503, 503, 503]
        assert {r.json()["codigo"] for r in respostas} == {"agenda_indisponivel"}
        assert outro_chale.status_code == 201

    @pytest.mark.parametrize("consulta", ["?chale=castelo", "?chale=", ""])
    async def test_chale_desconhecido(self, api: Cliente, consulta: str) -> None:
        resposta = await api.get(f"/api/v1/disponibilidade{consulta}")

        assert resposta.status_code == 400
        assert resposta.json() == {
            "erro": True,
            "codigo": "chale_desconhecido",
            "mensagem": "Chalé desconhecido.",
        }


class TestCotacao:
    async def test_valores_em_reais_como_no_site(self, api: Cliente) -> None:
        resposta = await api.get("/api/v1/cotacao", params=estadia())

        assert resposta.status_code == 200
        assert resposta.json() == {
            "chale": "maison",
            "entrada": "2027-01-15",
            "saida": "2027-01-18",
            "noites": 3,
            "minimoNoites": 1,
            "disponivel": True,
            "primeiraNoiteOcupada": None,
            "linhas": [
                {"rotulo": "sexta e sábado", "noites": 2, "diaria": 430, "subtotal": 860},
                {"rotulo": "domingo a quinta", "noites": 1, "diaria": 340, "subtotal": 340},
            ],
            "desconto": None,
            "limpeza": 0,
            "total": 1200,
            "sinal": 600,
        }

    async def test_diz_qual_e_a_primeira_noite_ocupada(self, api: Cliente) -> None:
        await pedir(api, entrada="2027-01-17", saida="2027-01-19")

        corpo = (await api.get("/api/v1/cotacao", params=estadia())).json()
        vizinha = (await api.get("/api/v1/cotacao", params=estadia(saida="2027-01-17"))).json()

        assert (corpo["disponivel"], corpo["primeiraNoiteOcupada"]) == (False, "2027-01-17")
        assert (vizinha["disponivel"], vizinha["primeiraNoiteOcupada"]) == (True, None)

    @pytest.mark.parametrize(
        ("entrada", "saida", "codigo", "mensagem"),
        [
            (
                "2027-01-09",
                "2027-01-12",
                "entrada_no_passado",
                "A entrada precisa ser de hoje em diante.",
            ),
            (
                "2028-01-11",
                "2028-01-12",
                "fora_da_agenda",
                "A agenda vai até segunda, 10/01/2028. Escolha uma entrada até lá.",
            ),
            (
                "2027-01-15",
                "2027-01-15",
                "saida_antes_da_entrada",
                "A saída precisa ser depois da entrada.",
            ),
            (
                "2028-01-10",
                "2028-01-12",
                "fora_da_agenda",
                "A agenda vai até terça, 11/01/2028.",
            ),
            (
                "2027-02-06",
                "2027-02-07",
                "estadia_minima",
                "Para entrada em 06/02, a estadia mínima é de 3 noites.",
            ),
        ],
    )
    async def test_datas_fora_das_regras_da_pousada(
        self, api: Cliente, entrada: str, saida: str, codigo: str, mensagem: str
    ) -> None:
        resposta = await api.get("/api/v1/cotacao", params=estadia(entrada, saida))

        assert resposta.status_code == 422
        assert resposta.json() == {"erro": True, "codigo": codigo, "mensagem": mensagem}

    @pytest.mark.parametrize("dia", ["15/01/2027", "20270115", "1800000000", "2027-02-30", ""])
    async def test_data_em_outro_formato(self, api: Cliente, dia: str) -> None:
        resposta = await api.get("/api/v1/cotacao", params=estadia(entrada=dia))

        assert resposta.status_code == 422
        assert resposta.json()["mensagem"] == "Confira os campos: entrada."


class TestPedido:
    async def test_cria_a_pre_reserva_e_segura_as_datas(self, api: Cliente) -> None:
        resposta = await pedir(api)

        assert resposta.status_code == 201
        corpo = resposta.json()
        assert set(corpo) == {"codigo", "expiraEm", "cotacao", "whatsappBaseUrl"}
        assert corpo["expiraEm"] == "2027-01-10T12:30:00-03:00"
        assert corpo["cotacao"] == (
            (await api.get("/api/v1/cotacao", params=estadia())).json()
            | {"disponivel": True, "primeiraNoiteOcupada": None}
        )
        assert await ocupado(api) == [["2027-01-15", "2027-01-18"]]

        link = urlsplit(corpo["whatsappBaseUrl"])
        assert (link.netloc, link.path) == ("wa.me", "/5511900000000")
        assert parse_qs(link.query)["text"] == [
            "Olá! Gostaria de reservar o Maison de sexta, 15/01/2027, a segunda, 18/01/2027 "
            "(3 noites), para 2 pessoas. Pela tabela do site, o total fica em R$ 1.200. "
            f"Código do pedido: {corpo['codigo']}. Vim pelo site."
        ]

    async def test_datas_ja_seguradas_dao_409(self, api: Cliente) -> None:
        await pedir(api)

        resposta = await pedir(api, entrada="2027-01-17", saida="2027-01-20")

        assert resposta.status_code == 409
        assert resposta.json()["codigo"] == "datas_ocupadas"

    @pytest.mark.parametrize("fonte", [FONTE_AIRBNB, FONTE_BOOKING], ids=["airbnb", "booking"])
    async def test_nao_reserva_uma_noite_vendida_em_outro_canal(
        self, abrir_api: AbrirApi, config: Config, pool: Pool, relogio: Relogio, fonte: Fonte
    ) -> None:
        vendida = EventoExterno("1", Estadia(date(2027, 1, 16), date(2027, 1, 17)))
        await Repositorio(pool, relogio, [fonte]).gravar_calendario(fonte, [vendida])

        async with abrir_api(dataclasses.replace(config, fontes=(fonte,)), sem_agendas()) as api:
            assert (await pedir(api)).status_code == 409
            assert (await pedir(api, chale="villetta")).status_code == 201

    async def test_expira_em_30_minutos_e_libera_as_datas(
        self, api: Cliente, relogio: Relogio
    ) -> None:
        await pedir(api)

        relogio.avancar(minutes=29, seconds=59)
        assert (await pedir(api)).status_code == 409

        relogio.avancar(seconds=1)
        assert await ocupado(api) == []
        assert (await pedir(api)).status_code == 201

    @pytest.mark.parametrize(
        ("mudancas", "campo"),
        [
            ({"nome": "Fulana"}, "nome"),
            ({"telefone": "11999999999"}, "telefone"),
            ({"pessoas": 3}, "pessoas"),
            ({"pessoas": 0}, "pessoas"),
            ({"pessoas": "2"}, "pessoas"),
            ({"entrada": 1_800_000_000}, "entrada"),
        ],
    )
    async def test_recusa_dado_pessoal_e_campo_invalido(
        self, api: Cliente, mudancas: dict[str, Any], campo: str
    ) -> None:
        resposta = await pedir(api, **mudancas)

        assert resposta.status_code == 422
        assert resposta.json()["mensagem"] == f"Confira os campos: {campo}."
        assert await ocupado(api) == []

    async def test_corpo_que_nao_e_json(self, api: Cliente) -> None:
        resposta = await api.post("/api/v1/pedidos", content="oi")

        assert resposta.status_code == 422
        assert resposta.json()["codigo"] == "json_invalido"

    async def test_decima_primeira_tentativa_seguida_da_429(self, api: Cliente) -> None:
        respostas = [await pedir(api) for _ in range(11)]

        assert [r.status_code for r in respostas] == [201] + [409] * 9 + [429]
        assert 0 < int(respostas[-1].headers["Retry-After"]) <= 900
        assert (await api.get("/api/v1/cotacao", params=estadia())).status_code == 200

    async def test_codigo_repetido_e_trocado_por_outro(
        self, api: Cliente, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        codigos = iter(["MV-AAAA", "MV-AAAA", "MV-BBBB"])
        monkeypatch.setattr("reservas.repositorio.gerar_codigo", lambda: next(codigos))

        primeiro = await pedir(api)
        segundo = await pedir(api, chale="villetta")

        assert (primeiro.json()["codigo"], segundo.json()["codigo"]) == ("MV-AAAA", "MV-BBBB")


class TestAnfitria:
    async def test_so_vai_para_o_airbnb_depois_de_confirmado(self, api: Cliente) -> None:
        codigo = (await pedir(api)).json()["codigo"]
        antes = await api.get(CALENDARIO_MAISON)

        resposta = await administrar(api, codigo, "confirmar")
        depois = await api.get(CALENDARIO_MAISON)

        assert ler_calendario(antes.content) == []
        assert resposta.status_code == 200
        assert resposta.json() == estadia() | {
            "codigo": codigo,
            "origem": "direta",
            "estado": "confirmada",
            "pessoas": 2,
            "total": 1200,
            "sinal": 600,
            "criadoEm": "2027-01-10T12:00:00-03:00",
            "expiraEm": None,
        }
        assert depois.headers["Content-Type"] == "text/calendar; charset=utf-8"
        assert ler_calendario(depois.content) == [
            EventoExterno(
                f"{codigo}@maisonvilleta.com.br", Estadia(date(2027, 1, 15), date(2027, 1, 18))
            )
        ]

    async def test_confirmar_e_cancelar_podem_repetir(self, api: Cliente) -> None:
        codigo = (await pedir(api)).json()["codigo"]

        confirmacoes = [await administrar(api, codigo, "confirmar") for _ in range(2)]
        calendario = (await api.get(CALENDARIO_MAISON)).text
        cancelamentos = [await administrar(api, codigo, "cancelar") for _ in range(2)]

        assert [r.status_code for r in confirmacoes + cancelamentos] == [200] * 4
        assert confirmacoes[0].json() == confirmacoes[1].json()
        assert cancelamentos[0].json() == cancelamentos[1].json()
        assert calendario.count("BEGIN:VEVENT") == 1
        assert await ocupado(api) == []

    async def test_reserva_confirmada_nao_expira(self, api: Cliente, relogio: Relogio) -> None:
        codigo = (await pedir(api)).json()["codigo"]
        await administrar(api, codigo, "confirmar")

        relogio.avancar(days=2)

        assert await ocupado(api) == [["2027-01-15", "2027-01-18"]]
        assert (await pedir(api)).status_code == 409

    async def test_pedido_expirado_volta_se_as_datas_continuam_livres(
        self, api: Cliente, relogio: Relogio
    ) -> None:
        codigo = (await pedir(api)).json()["codigo"]
        relogio.avancar(hours=2)
        await pedir(api, entrada="2027-01-20", saida="2027-01-21")

        resposta = await administrar(api, codigo, "confirmar")

        assert (resposta.status_code, resposta.json()["estado"]) == (200, "confirmada")

    async def test_pedido_expirado_perde_as_datas_para_quem_pediu_depois(
        self, api: Cliente, relogio: Relogio
    ) -> None:
        perdeu = (await pedir(api)).json()["codigo"]
        relogio.avancar(minutes=31)
        ganhou = (await pedir(api)).json()["codigo"]

        assert (await administrar(api, perdeu, "confirmar")).status_code == 409
        assert (await administrar(api, ganhou, "confirmar")).status_code == 200

    async def test_pedido_expirado_volta_mesmo_se_outro_tambem_venceu_nas_mesmas_datas(
        self, api: Cliente, relogio: Relogio
    ) -> None:
        primeiro = (await pedir(api)).json()["codigo"]
        relogio.avancar(minutes=31)
        await pedir(api)
        relogio.avancar(minutes=31)
        assert await ocupado(api) == []

        assert (await administrar(api, primeiro, "confirmar")).status_code == 200

    async def test_nao_confirma_se_o_airbnb_vendeu_as_datas_antes_do_sinal(
        self, abrir_api: AbrirApi, com_airbnb: Config, importar: Any
    ) -> None:
        await importar()
        async with abrir_api(com_airbnb, sem_agendas()) as api:
            codigo = (await pedir(api)).json()["codigo"]
            await importar(("2027-01-17", "2027-01-19"))

            resposta = await administrar(api, codigo, "confirmar")

        assert resposta.status_code == 409
        assert resposta.json()["codigo"] == "datas_ocupadas"

    async def test_pedido_cancelado_nao_volta(self, api: Cliente) -> None:
        codigo = (await pedir(api)).json()["codigo"]
        await administrar(api, codigo, "cancelar")

        resposta = await administrar(api, codigo, "confirmar")

        assert resposta.status_code == 409
        assert resposta.json()["codigo"] == "pedido_cancelado"

    @pytest.mark.parametrize("acao", ["confirmar", "cancelar"])
    async def test_pedido_que_nao_existe(self, api: Cliente, acao: str) -> None:
        assert (await administrar(api, "MV-ZZZZ", acao)).status_code == 404


class TestSessao:
    async def test_a_senha_certa_abre_as_rotas_por_12_horas(
        self, api: Cliente, relogio: Relogio
    ) -> None:
        assert (await api.get("/api/v1/admin/pedidos")).status_code == 401

        assert (await entrar(api)).status_code == 204

        relogio.avancar(hours=11, minutes=59, seconds=59)
        assert (await api.get("/api/v1/admin/pedidos")).status_code == 200
        relogio.avancar(seconds=1)
        vencida = await api.get("/api/v1/admin/pedidos")
        assert (vencida.status_code, vencida.json()["codigo"]) == (401, "sem_sessao")

    async def test_o_cookie_fica_fora_do_alcance_da_pagina_e_de_outros_sites(
        self, api: Cliente
    ) -> None:
        [cookie] = (await entrar(api)).headers.get_list("Set-Cookie")

        _, *atributos = cookie.split("; ")
        assert {atributo.lower() for atributo in atributos} == {
            "httponly",
            "secure",
            "samesite=strict",
            "path=/api/v1/admin",
            "max-age=43200",
        }

    @pytest.mark.parametrize("senha", ["errada", "", SENHA.upper(), f"{SENHA} "])
    async def test_senha_errada_da_401(self, api: Cliente, senha: str) -> None:
        resposta = await entrar(api, senha)

        assert (resposta.status_code, resposta.json()["codigo"]) == (401, "senha_errada")
        assert "Set-Cookie" not in resposta.headers
        assert (await api.get("/api/v1/admin/pedidos")).status_code == 401

    @pytest.mark.parametrize(
        ("metodo", "rota"),
        [
            ("GET", "/pedidos"),
            ("POST", "/pedidos/MV-AAAA/confirmar"),
            ("POST", "/pedidos/MV-AAAA/cancelar"),
            ("POST", "/bloqueios"),
            ("POST", "/reservas"),
            ("GET", "/precos/maison"),
            ("PUT", "/precos/maison/noites"),
            ("DELETE", "/precos/maison/noites"),
            ("PUT", "/precos/maison/descontos"),
        ],
    )
    async def test_toda_rota_da_anfitria_exige_a_sessao(
        self, api: Cliente, metodo: str, rota: str
    ) -> None:
        resposta = await api.request(metodo, f"/api/v1/admin{rota}", json=estadia())

        assert resposta.status_code == 401

    async def test_cookie_alterado_da_401(self, api: Cliente, relogio: Relogio) -> None:
        vence, assinatura = abrir_sessao(RESUMO_DA_SENHA, relogio()).split(".")
        de_outra_senha = abrir_sessao(resumir_senha(SENHA), relogio())
        falsos = [
            "",
            ".",
            vence,
            f"{vence}.",
            f"{int(vence) + 3600}.{assinatura}",
            f"{vence}.{assinatura[:-1]}{'0' if assinatura[-1] != '0' else '1'}",
            f"amanhã.{assinatura}",
            de_outra_senha,
        ]

        respostas = [
            await api.get("/api/v1/admin/pedidos", headers={b"Cookie": f"sessao={falso}".encode()})
            for falso in falsos
        ]
        certo = await api.get(
            "/api/v1/admin/pedidos", headers={"Cookie": f"sessao={vence}.{assinatura}"}
        )

        assert [r.status_code for r in respostas] == [401] * len(falsos)
        assert certo.status_code == 200

    async def test_sexta_tentativa_da_429_mesmo_com_a_senha_certa(self, api: Cliente) -> None:
        respostas = [await entrar(api, "errada") for _ in range(5)]
        sexta = await entrar(api)

        assert [r.status_code for r in respostas] == [401] * 5
        assert (sexta.status_code, sexta.json()["codigo"]) == (429, "muitas_tentativas")
        assert 0 < int(sexta.headers["Retry-After"]) <= 900
        assert (await pedir(api)).status_code == 201

    async def test_sair_encerra_a_sessao(self, api: Cliente) -> None:
        await entrar(api)

        saidas = [await api.delete("/api/v1/admin/sessao") for _ in range(2)]

        assert [r.status_code for r in saidas] == [204, 204]
        assert (await api.get("/api/v1/admin/pedidos")).status_code == 401

    async def test_senha_e_tokens_nao_configurados_nao_abrem_nada(
        self, abrir_api: AbrirApi, config: Config, relogio: Relogio
    ) -> None:
        sem_segredos = dataclasses.replace(
            config, resumo_da_senha="", tokens_ics={}, token_do_app=""
        )
        assinada_com_chave_vazia = abrir_sessao("", relogio())
        async with abrir_api(sem_segredos) as api:
            respostas = [
                await entrar(api, ""),
                await api.get(
                    "/api/v1/admin/pedidos",
                    headers={"Cookie": f"sessao={assinada_com_chave_vazia}"},
                ),
                await api.get("/calendarios/maison/.ics"),
                await api.get("/api/v1/ocupacoes?desde=2027-01-10"),
                await api.get(
                    "/api/v1/ocupacoes?desde=2027-01-10", headers={"Authorization": "Bearer "}
                ),
            ]

        assert [r.status_code for r in respostas] == [401, 401, 404, 401, 401]


class TestLista:
    async def test_mostra_pedidos_reservas_e_bloqueios_na_ordem_das_datas(
        self, api: Cliente
    ) -> None:
        confirmada = (await pedir(api, chale="villetta")).json()["codigo"]
        await administrar(api, confirmada, "confirmar")
        bloqueio = (await bloquear(api, chale="piemont", entrada="2027-01-12")).json()["codigo"]
        esperando = (await pedir(api)).json()["codigo"]

        assert await listar(api) == [
            {
                "codigo": bloqueio,
                "origem": "bloqueio",
                "estado": "confirmada",
                "chale": "piemont",
                "entrada": "2027-01-12",
                "saida": "2027-01-18",
                "pessoas": None,
                "total": None,
                "sinal": None,
                "expiraEm": None,
                "criadoEm": "2027-01-10T12:00:00-03:00",
            },
            {
                "codigo": esperando,
                "origem": "direta",
                "estado": "aguardando_sinal",
                "chale": "maison",
                "entrada": "2027-01-15",
                "saida": "2027-01-18",
                "pessoas": 2,
                "total": 1200,
                "sinal": 600,
                "expiraEm": "2027-01-10T12:30:00-03:00",
                "criadoEm": "2027-01-10T12:00:00-03:00",
            },
            {
                "codigo": confirmada,
                "origem": "direta",
                "estado": "confirmada",
                "chale": "villetta",
                "entrada": "2027-01-15",
                "saida": "2027-01-18",
                "pessoas": 2,
                "total": 1700,
                "sinal": 850,
                "expiraEm": None,
                "criadoEm": "2027-01-10T12:00:00-03:00",
            },
        ]

    async def test_pedido_que_passou_do_prazo_aparece_como_expirado(
        self, api: Cliente, relogio: Relogio
    ) -> None:
        codigo = (await pedir(api)).json()["codigo"]
        relogio.avancar(minutes=30)

        [pedido] = await listar(api)

        assert (pedido["codigo"], pedido["estado"]) == (codigo, "expirada")
        assert pedido["expiraEm"] is None

    async def test_pedido_abandonado_sai_da_lista_uma_semana_depois(
        self, api: Cliente, relogio: Relogio
    ) -> None:
        em_maio = {"entrada": "2027-05-10", "saida": "2027-05-13"}
        codigo = (await pedir(api, **em_maio)).json()["codigo"]
        relogio.avancar(days=6, hours=23)
        assert [pedido["codigo"] for pedido in await listar(api)] == [codigo]

        relogio.avancar(hours=1)
        assert await listar(api) == []

        # Se o sinal chegar mesmo assim, o código continua valendo.
        assert (await administrar(api, codigo, "confirmar")).status_code == 200
        assert [pedido["codigo"] for pedido in await listar(api)] == [codigo]

    async def test_nao_mostra_cancelados_nem_estadias_que_ja_terminaram(
        self, api: Cliente, relogio: Relogio
    ) -> None:
        cancelado = (await pedir(api, chale="piemont")).json()["codigo"]
        await administrar(api, cancelado, "cancelar")
        codigo = (await pedir(api)).json()["codigo"]
        await administrar(api, codigo, "confirmar")

        relogio.avancar(days=7)
        assert [pedido["codigo"] for pedido in await listar(api)] == [codigo]

        relogio.avancar(days=1)
        assert await listar(api) == []

    async def test_nao_mostra_as_reservas_do_airbnb_nem_do_google(
        self, abrir_api: AbrirApi, com_airbnb: Config, importar: Any
    ) -> None:
        await importar(("2027-01-15", "2027-01-18"))

        async with abrir_api(com_airbnb, sem_agendas()) as api:
            assert await listar(api) == []


class TestBloqueio:
    async def test_fecha_as_datas_para_o_hospede_e_para_o_airbnb(self, api: Cliente) -> None:
        resposta = await bloquear(api)
        codigo = resposta.json()["codigo"]

        assert resposta.status_code == 201
        assert resposta.json()["origem"] == "bloqueio"
        cotacao = (await api.get("/api/v1/cotacao", params=estadia())).json()
        assert (cotacao["disponivel"], cotacao["primeiraNoiteOcupada"]) == (False, "2027-01-15")
        assert await ocupado(api) == [["2027-01-15", "2027-01-18"]]
        calendario = await api.get(CALENDARIO_MAISON)
        assert "SUMMARY:Bloqueio" in calendario.text
        assert ler_calendario(calendario.content) == [
            EventoExterno(
                f"{codigo}@maisonvilleta.com.br", Estadia(date(2027, 1, 15), date(2027, 1, 18))
            )
        ]

    async def test_bloqueio_e_reserva_nao_dividem_uma_noite(self, api: Cliente) -> None:
        await pedir(api)
        em_cima_da_reserva = await bloquear(api, entrada="2027-01-17", saida="2027-01-20")
        await bloquear(api, entrada="2027-01-18", saida="2027-01-20")
        em_cima_do_bloqueio = await pedir(api, entrada="2027-01-19", saida="2027-01-21")

        assert [r.status_code for r in (em_cima_da_reserva, em_cima_do_bloqueio)] == [409, 409]
        assert em_cima_da_reserva.json()["codigo"] == "datas_ocupadas"
        assert em_cima_do_bloqueio.json()["codigo"] == "datas_ocupadas"
        assert await ocupado(api) == [["2027-01-15", "2027-01-20"]]

    async def test_nao_bloqueia_por_cima_do_airbnb(
        self, abrir_api: AbrirApi, com_airbnb: Config, importar: Any
    ) -> None:
        await importar(("2027-01-16", "2027-01-17"))

        async with abrir_api(com_airbnb, sem_agendas()) as api:
            assert (await bloquear(api)).status_code == 409

    async def test_pode_fechar_datas_de_um_pedido_que_venceu(
        self, api: Cliente, relogio: Relogio
    ) -> None:
        codigo = (await pedir(api)).json()["codigo"]
        relogio.avancar(minutes=30)

        assert (await bloquear(api)).status_code == 201
        assert (await administrar(api, codigo, "confirmar")).status_code == 409

    async def test_cancelar_o_bloqueio_libera_as_datas(self, api: Cliente) -> None:
        codigo = (await bloquear(api)).json()["codigo"]

        resposta = await administrar(api, codigo, "cancelar")

        assert (resposta.status_code, resposta.json()["estado"]) == (200, "cancelada")
        assert await ocupado(api) == []
        assert ler_calendario((await api.get(CALENDARIO_MAISON)).content) == []


class TestReservaAnotada:
    """A venda que a anfitriã fechou por fora, como no WhatsApp, e marca no painel."""

    async def test_ja_nasce_confirmada_em_todos_os_lugares(self, api: Cliente) -> None:
        resposta = await anotar(api)
        reserva = resposta.json()

        assert resposta.status_code == 201
        assert (reserva["origem"], reserva["estado"]) == ("direta", "confirmada")
        assert (reserva["pessoas"], reserva["total"], reserva["sinal"]) == (None, None, None)
        assert await listar(api) == [reserva]
        assert await ocupado(api) == [["2027-01-15", "2027-01-18"]]
        assert (await ocupacoes(api))["ocupacoes"] == [estadia() | {"origem": "direta"}]
        calendario = await api.get(CALENDARIO_MAISON)
        assert "SUMMARY:Reserva direta" in calendario.text
        assert ler_calendario(calendario.content) == [
            EventoExterno(
                f"{reserva['codigo']}@maisonvilleta.com.br",
                Estadia(date(2027, 1, 15), date(2027, 1, 18)),
            )
        ]

    async def test_nao_divide_uma_noite_com_pedido_bloqueio_nem_outra_reserva(
        self, api: Cliente
    ) -> None:
        await pedir(api)
        await bloquear(api, entrada="2027-01-18", saida="2027-01-20")
        await anotar(api, entrada="2027-01-20", saida="2027-01-22")

        em_cima = [
            await anotar(api, entrada=entrada, saida=saida)
            for entrada, saida in [
                ("2027-01-17", "2027-01-18"),
                ("2027-01-19", "2027-01-20"),
                ("2027-01-21", "2027-01-23"),
            ]
        ]

        assert [(r.status_code, r.json()["codigo"]) for r in em_cima] == [
            (409, "datas_ocupadas")
        ] * 3
        assert await ocupado(api) == [["2027-01-15", "2027-01-22"]]

    async def test_avisa_quando_o_airbnb_ja_vendeu_a_noite(
        self, abrir_api: AbrirApi, com_airbnb: Config, importar: Any
    ) -> None:
        await importar(("2027-01-16", "2027-01-17"))

        async with abrir_api(com_airbnb, sem_agendas()) as api:
            assert (await anotar(api)).status_code == 409

    async def test_cancelar_libera_as_datas_e_ela_nao_volta(self, api: Cliente) -> None:
        codigo = (await anotar(api)).json()["codigo"]

        cancelada = await administrar(api, codigo, "cancelar")

        assert (cancelada.status_code, cancelada.json()["estado"]) == (200, "cancelada")
        assert await ocupado(api) == []
        assert (await administrar(api, codigo, "confirmar")).status_code == 409


@pytest.mark.parametrize("marcar", [bloquear, anotar], ids=["bloqueio", "reserva"])
class TestNoitesMarcadasPelaAnfitria:
    """As regras de data que valem para o bloqueio e para a reserva anotada."""

    async def test_uma_noite_basta_mesmo_quando_a_estadia_minima_e_maior(
        self, api: Cliente, marcar: Marcar
    ) -> None:
        carnaval = {"entrada": "2027-02-06", "saida": "2027-02-07"}

        assert (await pedir(api, **carnaval)).json()["codigo"] == "estadia_minima"
        assert (await marcar(api, **carnaval)).status_code == 201

    @pytest.mark.parametrize(
        ("mudancas", "codigo"),
        [
            ({"entrada": "2027-01-09"}, "entrada_no_passado"),
            ({"saida": "2027-01-15"}, "saida_antes_da_entrada"),
            ({"saida": "2028-01-12"}, "fora_da_agenda"),
            ({"nome": "Ana"}, "campos_invalidos"),
        ],
    )
    async def test_recusa_datas_fora_da_agenda_e_campos_a_mais(
        self, api: Cliente, marcar: Marcar, mudancas: dict[str, Any], codigo: str
    ) -> None:
        resposta = await marcar(api, **mudancas)

        assert (resposta.status_code, resposta.json()["codigo"]) == (422, codigo)
        assert await listar(api) == []


class TestOcupacoes:
    async def test_diz_por_qual_canal_cada_estadia_veio(
        self, abrir_api: AbrirApi, config: Config, pool: Pool, relogio: Relogio
    ) -> None:
        fontes = (FONTE_AIRBNB, FONTE_BOOKING)
        repositorio = Repositorio(pool, relogio, fontes)
        for fonte, entrada in zip(fontes, (date(2027, 1, 12), date(2027, 1, 20)), strict=True):
            vendida = EventoExterno("1", Estadia(entrada, entrada + timedelta(days=2)))
            await repositorio.gravar_calendario(fonte, [vendida])

        async with abrir_api(dataclasses.replace(config, fontes=fontes), sem_agendas()) as api:
            await administrar(api, (await pedir(api)).json()["codigo"], "confirmar")
            await bloquear(api, chale="piemont")
            corpo = await ocupacoes(api)

        assert corpo["ocupacoes"] == [
            estadia("2027-01-12", "2027-01-14") | {"origem": "airbnb"},
            estadia() | {"origem": "direta"},
            estadia() | {"origem": "bloqueio", "chale": "piemont"},
            estadia("2027-01-20", "2027-01-22") | {"origem": "booking"},
        ]

    async def test_o_pedido_so_entra_enquanto_esta_confirmado(self, api: Cliente) -> None:
        codigo = (await pedir(api)).json()["codigo"]
        esperando = await ocupacoes(api)
        await administrar(api, codigo, "confirmar")
        confirmado = await ocupacoes(api)
        await administrar(api, codigo, "cancelar")
        cancelado = await ocupacoes(api)

        assert [len(corpo["ocupacoes"]) for corpo in (esperando, confirmado, cancelado)] == [
            0,
            1,
            0,
        ]

    async def test_o_dia_pedido_decide_quais_estadias_passadas_aparecem(
        self, abrir_api: AbrirApi, com_airbnb: Config, importar: Any
    ) -> None:
        await importar(("2027-01-02", "2027-01-05"), ("2027-01-05", "2027-01-08"))

        async with abrir_api(com_airbnb, sem_agendas()) as api:
            entradas = {
                desde: [uma["entrada"] for uma in (await ocupacoes(api, desde))["ocupacoes"]]
                for desde in ("2027-01-04", "2027-01-05", "2027-01-08")
            }

        assert entradas == {
            "2027-01-04": ["2027-01-02", "2027-01-05"],
            "2027-01-05": ["2027-01-05"],
            "2027-01-08": [],
        }

    async def test_agenda_que_parou_e_avisada_e_as_reservas_dela_continuam(
        self, abrir_api: AbrirApi, com_airbnb: Config, importar: Any, relogio: Relogio
    ) -> None:
        await importar(("2027-01-15", "2027-01-18"))
        async with abrir_api(com_airbnb, sem_agendas()) as api:
            em_dia = await ocupacoes(api)
            relogio.avancar(hours=1, seconds=1)
            parada = await ocupacoes(api)

        assert [corpo["fontes"][0]["emDia"] for corpo in (em_dia, parada)] == [True, False]
        assert parada["fontes"][0]["origem"] == "airbnb"
        assert parada["ocupacoes"] == em_dia["ocupacoes"] == [estadia() | {"origem": "airbnb"}]

    async def test_agenda_que_saiu_da_configuracao_sai_da_lista(
        self, abrir_api: AbrirApi, config: Config, importar: Any
    ) -> None:
        await importar(("2027-01-15", "2027-01-18"))
        so_google = dataclasses.replace(config, fontes=(FONTE_GOOGLE,))

        async with abrir_api(so_google, sem_agendas()) as api:
            assert (await ocupacoes(api))["ocupacoes"] == []

    @pytest.mark.parametrize(
        "cabecalhos",
        [
            {},
            {"Authorization": "Bearer errado"},
            {"Authorization": f"Basic {TOKEN_DO_APP}"},
            ANFITRIA,
        ],
        ids=["sem-token", "token-errado", "outro-esquema", "sessao-da-anfitria"],
    )
    async def test_so_abre_com_o_token_do_app(
        self, api: Cliente, cabecalhos: dict[str, str]
    ) -> None:
        resposta = await api.get("/api/v1/ocupacoes?desde=2027-01-10", headers=cabecalhos)

        assert (resposta.status_code, resposta.json()["codigo"]) == (401, "token_invalido")

    async def test_o_token_do_app_nao_abre_o_painel(self, api: Cliente) -> None:
        codigo = (await pedir(api)).json()["codigo"]

        respostas = [
            await api.get("/api/v1/admin/pedidos", headers=DO_APP),
            await api.post(f"/api/v1/admin/pedidos/{codigo}/confirmar", headers=DO_APP),
        ]

        assert [r.status_code for r in respostas] == [401, 401]


class TestCalendarioExportado:
    @pytest.mark.parametrize(
        "caminho",
        [
            "/calendarios/maison/errado.ics",
            f"/calendarios/maison/{TOKEN_ICS}-villetta.ics",
            f"/calendarios/castelo/{TOKEN_ICS}-maison.ics",
            "/calendarios/maison/%C3%A7.ics",
        ],
    )
    async def test_link_errado_da_404(self, api: Cliente, caminho: str) -> None:
        assert (await api.get(caminho)).status_code == 404


class TestOperacao:
    async def test_saude_sem_fontes(self, api: Cliente) -> None:
        resposta = await api.get("/healthz")

        assert (resposta.status_code, resposta.json()) == (200, {"banco": "ok", "fontes": []})

    async def test_saude_avisa_quando_uma_agenda_fica_uma_hora_sem_responder(
        self, abrir_api: AbrirApi, com_airbnb: Config, importar: Any, relogio: Relogio
    ) -> None:
        await importar()
        async with abrir_api(com_airbnb, sem_agendas()) as api:
            relogio.avancar(minutes=60)
            em_dia = await api.get("/healthz")
            relogio.avancar(seconds=1)
            atrasada = await api.get("/healthz")

        assert em_dia.status_code == 200
        assert atrasada.status_code == 503
        assert atrasada.json()["fontes"][0] == {
            "chale": "maison",
            "origem": "airbnb",
            "emDia": False,
            "segundosDesdeAUltima": 3601,
        }

    @pytest.fixture
    def banco_que_vai_cair(self) -> Iterator[tuple[str, sql.Composed]]:
        nome = sql.Identifier(f"teste_{secrets.token_hex(4)}")
        apagar = sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(nome)
        with psycopg.connect(SERVIDOR, autocommit=True) as conexao:
            conexao.execute(sql.SQL("CREATE DATABASE {}").format(nome))
            yield make_conninfo(SERVIDOR, dbname=nome.as_string().strip('"')), apagar
            conexao.execute(apagar)

    async def test_banco_fora_do_ar_da_503(
        self,
        abrir_api: AbrirApi,
        config: Config,
        banco_que_vai_cair: tuple[str, sql.Composed],
    ) -> None:
        url, derrubar = banco_que_vai_cair
        async with abrir_api(dataclasses.replace(config, url_do_banco=url)) as api:
            assert (await api.get("/healthz")).status_code == 200
            with psycopg.connect(SERVIDOR, autocommit=True) as conexao:
                conexao.execute(derrubar)

            saude, disponibilidade, pedido = await asyncio.gather(
                api.get("/healthz"), api.get("/api/v1/disponibilidade?chale=maison"), pedir(api)
            )

        assert (saude.status_code, saude.json()["banco"]) == (503, "fora do ar")
        assert disponibilidade.status_code == pedido.status_code == 503
        assert disponibilidade.json()["codigo"] == "banco_indisponivel"

    async def test_banco_que_reiniciou_atende_ja_na_proxima_requisicao(
        self,
        abrir_api: AbrirApi,
        config: Config,
        banco_que_vai_cair: tuple[str, sql.Composed],
    ) -> None:
        url, _ = banco_que_vai_cair
        async with abrir_api(dataclasses.replace(config, url_do_banco=url)) as api:
            await asyncio.gather(*(api.get("/healthz") for _ in range(30)))
            with psycopg.connect(url, autocommit=True) as conexao:
                conexao.execute(
                    "SELECT pg_terminate_backend(pid, 5000) FROM pg_stat_activity "
                    "WHERE datname = current_database() AND pid <> pg_backend_pid()"
                )
            saude = await api.get("/healthz")

        assert saude.status_code == 200

    async def test_toda_resposta_leva_os_cabecalhos_padrao(
        self, api: Cliente, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def quebrar(*_: object) -> None:
            raise RuntimeError("defeito")

        certa = await api.get("/api/v1/cotacao", params=estadia())
        invalida = await api.get("/api/v1/cotacao", params=estadia(entrada="amanhã"))
        sem_rota = await api.get("/nada")
        metodo_errado = await api.delete("/healthz")
        monkeypatch.setattr(Repositorio, "periodos_ocupados", quebrar)
        quebrada = await api.get("/api/v1/cotacao", params=estadia())

        respostas = [certa, invalida, sem_rota, metodo_errado, quebrada]
        assert [r.status_code for r in respostas] == [200, 422, 404, 405, 500]
        for resposta in respostas:
            assert resposta.headers["Content-Type"] == "application/json"
            assert resposta.headers["X-Content-Type-Options"] == "nosniff"
            assert resposta.headers["X-Robots-Tag"] == "noindex"
        assert "defeito" not in quebrada.text
        for errada in respostas[1:]:
            assert set(errada.json()) == {"erro", "codigo", "mensagem"}

    async def test_so_o_site_da_pousada_chama_a_api_pelo_navegador(self, api: Cliente) -> None:
        do_site, de_fora = [
            await api.get("/api/v1/cotacao", params=estadia(), headers={"Origin": origem})
            for origem in ("https://site.test", "https://outro.test")
        ]

        assert do_site.headers["Access-Control-Allow-Origin"] == "https://site.test"
        assert "Access-Control-Allow-Origin" not in de_fora.headers


async def test_chales_nao_interferem_entre_si(api: Cliente) -> None:
    for chale in Chale:
        assert (await pedir(api, chale=chale.value)).status_code == 201

    assert [await ocupado(api, chale.value) for chale in Chale] == [
        [["2027-01-15", "2027-01-18"]]
    ] * 3


class TestPrecos:
    """A anfitriã copia o calendário do Airbnb, e o site e a cotação passam a usar."""

    PIEMONT = "/api/v1/admin/precos/piemont"

    async def mudar(self, api: Cliente, **mudancas: Any) -> httpx.Response:
        # Sexta a domingo, sem o desconto de última hora, que vai até 24/01.
        noites = {"entrada": "2027-01-29", "saida": "2027-02-01", "preco": 700}
        return await api.put(f"{self.PIEMONT}/noites", json=noites | mudancas, headers=ANFITRIA)

    async def mudar_descontos(self, api: Cliente, **mudancas: int) -> httpx.Response:
        descontos = {"semana": 0, "ultimaHora": 5, "diasDaUltimaHora": 14}
        return await api.put(
            f"{self.PIEMONT}/descontos", json=descontos | mudancas, headers=ANFITRIA
        )

    async def no_site(self, api: Cliente) -> dict[str, Any]:
        resposta = await api.get("/api/v1/precos")
        assert resposta.status_code == 200
        assert set(resposta.json()) == {"maison", "villetta", "piemont"}
        do_piemont: dict[str, Any] = resposta.json()["piemont"]
        return do_piemont

    async def total(self, api: Cliente, entrada: str, saida: str) -> float:
        consulta = {"chale": "piemont", "entrada": entrada, "saida": saida}
        total: float = (await api.get("/api/v1/cotacao", params=consulta)).json()["total"]
        return total

    async def test_antes_da_primeira_copia_vale_a_tabela(self, api: Cliente) -> None:
        calendario = (await api.get(self.PIEMONT, headers=ANFITRIA)).json()

        assert await self.no_site(api) == {
            "noites": {},
            "descontos": {"semana": 0, "ultimaHora": 0, "diasDaUltimaHora": 14},
        }
        assert len(calendario["noites"]) == 366
        assert calendario["noites"]["2027-01-14"] == {"preco": 450, "daTabela": True}
        assert calendario["noites"]["2027-01-15"] == {"preco": 590, "daTabela": True}
        assert calendario["noites"]["2027-02-05"] == {"preco": 700, "daTabela": True}

    async def test_o_preco_copiado_vale_no_site_na_cotacao_e_no_pedido(self, api: Cliente) -> None:
        resposta = await self.mudar(api, preco=700, noFimDeSemana=812.5)

        assert resposta.status_code == 200
        noites = resposta.json()["noites"]
        assert [noites[f"2027-01-{dia}"] for dia in (28, 29, 30, 31)] == [
            {"preco": 450, "daTabela": True},
            {"preco": 812.5, "daTabela": False},
            {"preco": 812.5, "daTabela": False},
            {"preco": 700, "daTabela": False},
        ]
        assert (await self.no_site(api))["noites"] == {
            "2027-01-29": 812.5,
            "2027-01-30": 812.5,
            "2027-01-31": 700,
        }
        datas = {"entrada": "2027-01-29", "saida": "2027-02-01"}
        assert await self.total(api, **datas) == 2325
        pedido = (await pedir(api, chale="piemont", **datas)).json()
        assert (pedido["cotacao"]["total"], pedido["cotacao"]["sinal"]) == (2325, 1162.5)
        assert await self.total(api, "2027-01-28", "2027-01-30") == 450 + 813
        assert (await api.get("/api/v1/cotacao", params=estadia())).json()["total"] == 1200

    async def test_perto_do_dia_o_valor_copiado_ja_tem_o_desconto(self, api: Cliente) -> None:
        await self.mudar_descontos(api)
        perto = {"entrada": "2027-01-22", "saida": "2027-01-23", "preco": 685}
        noites = (await self.mudar(api, **perto)).json()["noites"]

        assert noites["2027-01-22"] == {"preco": 685, "daTabela": False}
        # O site guarda o preço cheio e dá o desconto na conta.
        assert (await self.no_site(api))["noites"] == {"2027-01-22": 721.05}
        cotacao = (
            await api.get(
                "/api/v1/cotacao",
                params={"chale": "piemont", "entrada": "2027-01-22", "saida": "2027-01-23"},
            )
        ).json()
        assert cotacao["linhas"] == [{"rotulo": "", "noites": 1, "diaria": 722, "subtotal": 722}]
        assert cotacao["desconto"] == {
            "nome": "Desconto de última hora",
            "rotulo": "5% nas noites dos próximos 14 dias",
            "valor": 37,
        }
        assert cotacao["total"] == 685

    async def test_o_desconto_chega_sozinho_quando_o_dia_se_aproxima(
        self, api: Cliente, relogio: Relogio
    ) -> None:
        await self.mudar_descontos(api)
        await self.mudar(api, preco=700)
        sexta = ("2027-01-29", "2027-01-30")
        antes = await self.total(api, *sexta)
        relogio.avancar(days=5)

        assert (antes, await self.total(api, *sexta)) == (700, 665)

    async def test_mudar_o_desconto_nao_muda_o_preco_cheio(self, api: Cliente) -> None:
        await self.mudar(api, preco=700)
        antes = (await self.no_site(api))["noites"]

        resposta = await self.mudar_descontos(api, semana=15, ultimaHora=10, diasDaUltimaHora=28)

        assert resposta.json()["descontos"] == {
            "semana": 15,
            "ultimaHora": 10,
            "diasDaUltimaHora": 28,
        }
        assert resposta.json()["noites"]["2027-01-29"] == {"preco": 630, "daTabela": False}
        assert (await self.no_site(api))["noites"] == antes

    async def test_repetir_nao_muda_nada_e_cada_noite_pode_voltar_a_tabela(
        self, api: Cliente
    ) -> None:
        primeira = await self.mudar(api)
        segunda = await self.mudar(api)
        sabado = {"entrada": "2027-01-30", "saida": "2027-01-31"}
        voltas = [
            await api.delete(f"{self.PIEMONT}/noites", params=sabado, headers=ANFITRIA)
            for _ in range(2)
        ]

        assert primeira.json() == segunda.json()
        assert voltas[0].json() == voltas[1].json()
        assert voltas[0].json()["noites"]["2027-01-30"] == {"preco": 590, "daTabela": True}
        assert list((await self.no_site(api))["noites"]) == ["2027-01-29", "2027-01-31"]

    async def test_a_noite_que_passou_sai_do_site(self, api: Cliente, relogio: Relogio) -> None:
        await self.mudar(api)
        relogio.avancar(days=20)

        assert list((await self.no_site(api))["noites"]) == ["2027-01-30", "2027-01-31"]

    @pytest.mark.parametrize(
        ("mudancas", "codigo"),
        [
            ({"preco": 57}, "preco_fora_do_comum"),
            ({"preco": 7000}, "preco_fora_do_comum"),
            ({"noFimDeSemana": 57}, "preco_fora_do_comum"),
            ({"preco": 0}, "campos_invalidos"),
            ({"preco": "700"}, "campos_invalidos"),
            ({"preco": None}, "campos_invalidos"),
            ({"entrada": "2027-01-09"}, "entrada_no_passado"),
            ({"saida": "2027-01-29"}, "saida_antes_da_entrada"),
            ({"saida": "2028-01-12"}, "fora_da_agenda"),
        ],
    )
    async def test_recusa_preco_estranho_e_datas_fora_da_agenda(
        self, api: Cliente, mudancas: dict[str, Any], codigo: str
    ) -> None:
        resposta = await self.mudar(api, **mudancas)

        assert (resposta.status_code, resposta.json()["codigo"]) == (422, codigo)
        assert (await self.no_site(api))["noites"] == {}

    @pytest.mark.parametrize(
        "mudancas", [{"semana": 100}, {"ultimaHora": -1}, {"diasDaUltimaHora": 0}, {"mes": 20}]
    )
    async def test_recusa_desconto_impossivel(self, api: Cliente, mudancas: dict[str, int]) -> None:
        resposta = await self.mudar_descontos(api, **mudancas)

        assert (resposta.status_code, resposta.json()["codigo"]) == (422, "campos_invalidos")
        assert (await self.no_site(api))["descontos"]["ultimaHora"] == 0
