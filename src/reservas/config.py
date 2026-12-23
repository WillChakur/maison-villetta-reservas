"""Configuração lida das variáveis de ambiente. O arquivo .env.exemplo descreve cada uma."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from reservas.dominio.chales import Chale
from reservas.dominio.pedidos import Origem
from reservas.sessao import e_resumo

RAIZ = Path(__file__).resolve().parents[2]
PASTA_SQL = RAIZ / "sql"
TABELA_DE_PRECOS = RAIZ / "dados/precos.json"


@dataclass(frozen=True, slots=True)
class Fonte:
    """Um calendário de fora. O link é secreto: quem o tem lê a agenda do chalé."""

    chale: Chale
    origem: Origem
    url: str = field(repr=False)


@dataclass(frozen=True, slots=True, kw_only=True)
class Config:
    url_do_banco: str = field(repr=False)
    numero_do_whatsapp: str
    resumo_da_senha: str = field(default="", repr=False)
    tokens_ics: Mapping[str, str] = field(default_factory=dict, repr=False)
    token_do_app: str = field(default="", repr=False)
    fontes: tuple[Fonte, ...] = ()
    origens_permitidas: tuple[str, ...] = ()

    @classmethod
    def do_ambiente(cls, ambiente: Mapping[str, str]) -> "Config":
        faltando = [n for n in ("DATABASE_URL", "WHATSAPP_NUMERO") if not ambiente.get(n)]
        if faltando:
            raise ValueError(f"defina as variáveis de ambiente: {', '.join(faltando)}")

        resumo_da_senha = ambiente.get("ADMIN_SENHA_SCRYPT", "")
        if resumo_da_senha and not e_resumo(resumo_da_senha):
            # Sem mostrar o valor, que pode ser a própria senha.
            raise ValueError("gere o ADMIN_SENHA_SCRYPT com python3 src/reservas/sessao.py")

        return cls(
            url_do_banco=ambiente["DATABASE_URL"],
            numero_do_whatsapp=ambiente["WHATSAPP_NUMERO"],
            resumo_da_senha=resumo_da_senha,
            tokens_ics={
                chale: token
                for chale in Chale
                if (token := ambiente.get(f"ICS_TOKEN_{chale.name}", ""))
            },
            token_do_app=ambiente.get("APP_TOKEN", ""),
            fontes=tuple(
                Fonte(chale, origem, url)
                for chale in Chale
                for origem in (Origem.AIRBNB, Origem.BOOKING, Origem.GOOGLE)
                if (url := ambiente.get(f"ICAL_{chale.name}_{origem.name}", ""))
            ),
            origens_permitidas=tuple(ambiente.get("ORIGENS_PERMITIDAS", "").split()),
        )
