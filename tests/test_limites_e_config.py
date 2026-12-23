import pytest

from reservas.config import Config
from reservas.dominio.chales import Chale
from reservas.dominio.pedidos import Origem
from reservas.limites import LimitePorVisitante
from reservas.sessao import resumir_senha


class Cronometro:
    segundos = 0.0

    def __call__(self) -> float:
        return self.segundos


def test_libera_de_novo_quando_a_janela_termina() -> None:
    cronometro = Cronometro()
    limite = LimitePorVisitante(maximo=2, janela=900, relogio=cronometro)

    assert [limite.segundos_de_espera("203.0.113.1") for _ in range(3)] == [0, 0, 900]
    assert limite.segundos_de_espera("203.0.113.2") == 0

    cronometro.segundos = 899
    assert limite.segundos_de_espera("203.0.113.1") == 1
    cronometro.segundos = 900
    assert limite.segundos_de_espera("203.0.113.1") == 0


def test_enderecos_ipv6_da_mesma_casa_contam_juntos() -> None:
    limite = LimitePorVisitante(maximo=1, janela=900, relogio=Cronometro())

    assert limite.segundos_de_espera("2001:db8:1:1::1") == 0
    assert limite.segundos_de_espera("2001:db8:1:1:ffff::9") == 900
    assert limite.segundos_de_espera("2001:db8:1:2::1") == 0


def test_config_le_tokens_e_fontes_de_cada_chale() -> None:
    config = Config.do_ambiente(
        {
            "DATABASE_URL": "postgresql://banco",
            "WHATSAPP_NUMERO": "5511900000000",
            "ICS_TOKEN_MAISON": "abc",
            "ICS_TOKEN_VILLETTA": "",
            "APP_TOKEN": "def",
            "ICAL_MAISON_AIRBNB": "https://airbnb.test/1.ics",
            "ICAL_MAISON_BOOKING": "https://booking.test/1.ics",
            "ICAL_PIEMONT_GOOGLE": "https://google.test/3.ics",
            "ICAL_PIEMONT_AIRBNB": "",
            "ORIGENS_PERMITIDAS": "https://a.test https://b.test",
        }
    )

    assert config.tokens_ics == {"maison": "abc"}
    assert config.token_do_app == "def"
    assert [(fonte.chale, fonte.origem, fonte.url) for fonte in config.fontes] == [
        (Chale.MAISON, Origem.AIRBNB, "https://airbnb.test/1.ics"),
        (Chale.MAISON, Origem.BOOKING, "https://booking.test/1.ics"),
        (Chale.PIEMONT, Origem.GOOGLE, "https://google.test/3.ics"),
    ]
    assert config.origens_permitidas == ("https://a.test", "https://b.test")


def test_config_diz_quais_variaveis_faltam() -> None:
    with pytest.raises(ValueError, match="DATABASE_URL, WHATSAPP_NUMERO"):
        Config.do_ambiente({})


def test_config_recusa_a_senha_em_texto_puro_sem_mostrar_qual_e() -> None:
    ambiente = {"DATABASE_URL": "postgresql://banco", "WHATSAPP_NUMERO": "5511900000000"}

    with pytest.raises(ValueError, match="ADMIN_SENHA_SCRYPT") as erro:
        Config.do_ambiente(ambiente | {"ADMIN_SENHA_SCRYPT": "minha senha"})

    assert "minha senha" not in str(erro.value)
    assert Config.do_ambiente(ambiente | {"ADMIN_SENHA_SCRYPT": resumir_senha("minha senha")})


def test_segredos_nao_aparecem_quando_a_config_e_impressa() -> None:
    resumo = resumir_senha("minha senha")
    config = Config.do_ambiente(
        {
            "DATABASE_URL": "postgresql://reservas:SEGREDO@db/reservas",
            "WHATSAPP_NUMERO": "5511900000000",
            "ADMIN_SENHA_SCRYPT": resumo,
            "ICS_TOKEN_MAISON": "SEGREDO",
            "APP_TOKEN": "SEGREDO",
            "ICAL_MAISON_AIRBNB": "https://airbnb.test/1.ics?t=SEGREDO",
        }
    )

    assert "SEGREDO" not in repr(config)
    assert resumo not in repr(config)
