"""Formato das requisições e respostas HTTP. Por dentro os valores são centavos; no JSON, reais."""

import re
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    PlainSerializer,
    WithJsonSchema,
)
from pydantic.alias_generators import to_camel

from reservas.dominio.chales import HOSPEDES_POR_CHALE, Chale
from reservas.dominio.pedidos import Estado, Origem
from reservas.dominio.precos import Preco, em_reais


def _so_ano_mes_dia(valor: object) -> object:
    """O tipo date do Pydantic também aceita números, que viram datas de 1970."""
    if not isinstance(valor, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", valor, re.ASCII):
        raise ValueError("use o formato AAAA-MM-DD")
    return valor


Dia = Annotated[date, BeforeValidator(_so_ano_mes_dia)]
Reais = Annotated[
    int,
    PlainSerializer(em_reais),
    WithJsonSchema({"type": "number", "examples": [1200]}, mode="serialization"),
]
PrecoDigitado = Annotated[
    Preco, WithJsonSchema({"type": "number", "examples": [570]}, mode="validation")
]


class _Modelo(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel, validate_by_name=True, serialize_by_alias=True
    )


class Erro(_Modelo):
    erro: Literal[True] = True
    codigo: str
    mensagem: str


class AgendaLigada(_Modelo):
    chale: Chale
    agenda: Literal[True]
    atualizado_em: datetime
    ocupado: Annotated[
        list[tuple[date, date]],
        Field(description="Pares [primeira noite, dia da saída]. O dia da saída fica livre."),
    ]


class AgendaDesligada(_Modelo):
    """O chalé não tem agenda ligada, então a API não sabe quais noites estão livres."""

    chale: Chale
    agenda: Literal[False]


class LinhaDaCotacao(_Modelo):
    rotulo: str
    noites: int
    diaria: Reais
    subtotal: Reais


class DescontoDaCotacao(_Modelo):
    nome: str
    rotulo: str
    valor: Reais


class CotacaoDaEstadia(_Modelo):
    chale: Chale
    entrada: date
    saida: date
    noites: int
    minimo_noites: int
    disponivel: bool
    primeira_noite_ocupada: date | None
    linhas: list[LinhaDaCotacao]
    desconto: DescontoDaCotacao | None
    limpeza: Reais
    total: Reais
    sinal: Reais | None


class NovoPedido(_Modelo):
    """Sem nome, telefone nem e-mail. Um campo a mais é recusado para nada pessoal chegar aqui."""

    model_config = ConfigDict(extra="forbid")

    chale: Chale
    entrada: Dia
    saida: Dia
    pessoas: Annotated[int, Field(strict=True, ge=1, le=HOSPEDES_POR_CHALE)]


class PedidoCriado(_Modelo):
    codigo: Annotated[str, Field(examples=["MV-7K2Q"])]
    expira_em: datetime
    cotacao: CotacaoDaEstadia
    whatsapp_base_url: str


class NovaSessao(_Modelo):
    senha: str


class NoitesDoChale(_Modelo):
    """O que a anfitriã marca no calendário: uma reserva que ela já fechou ou um bloqueio."""

    model_config = ConfigDict(extra="forbid")

    chale: Chale
    entrada: Dia
    saida: Dia


class PedidoDaAnfitria(_Modelo):
    """Um pedido, uma reserva ou um bloqueio. Só o que o hóspede pediu tem pessoas e valores."""

    codigo: str
    origem: Origem
    estado: Estado
    chale: Chale
    entrada: date
    saida: date
    pessoas: int | None
    total: Reais | None
    sinal: Reais | None
    criado_em: datetime
    expira_em: datetime | None


class DescontosDoAnuncio(_Modelo):
    """Os descontos do anúncio no Airbnb, em porcento. Zero é sem desconto."""

    model_config = ConfigDict(extra="forbid", from_attributes=True)

    semana: Annotated[int, Field(strict=True, ge=0, le=99, description="Em 7 noites ou mais")]
    ultima_hora: Annotated[int, Field(strict=True, ge=0, le=99)]
    dias_da_ultima_hora: Annotated[int, Field(strict=True, ge=1, le=365)]


class PrecosDoChale(_Modelo):
    """As noites copiadas do Airbnb, antes dos descontos. As outras seguem a tabela do site."""

    noites: dict[date, Reais]
    descontos: DescontosDoAnuncio


class PrecoDasNoites(_Modelo):
    """O valor que o calendário do Airbnb mostra hoje para as noites de [entrada, saída)."""

    model_config = ConfigDict(extra="forbid")

    entrada: Dia
    saida: Dia
    preco: PrecoDigitado
    no_fim_de_semana: Annotated[
        PrecoDigitado | None, Field(description="Sexta e sábado, quando o preço é outro")
    ] = None


class NoiteNoCalendario(_Modelo):
    preco: Annotated[Reais, Field(description="Como o calendário do Airbnb mostra hoje")]
    da_tabela: bool


class CalendarioDePrecos(_Modelo):
    """O que o site cobra em cada noite dos próximos 12 meses."""

    noites: dict[date, NoiteNoCalendario]
    descontos: DescontosDoAnuncio


class SaudeDaFonte(_Modelo):
    chale: Chale
    origem: Origem
    em_dia: bool
    segundos_desde_a_ultima: int | None


class Saude(_Modelo):
    banco: Literal["ok", "fora do ar"]
    fontes: list[SaudeDaFonte]


class OcupacaoDoChale(_Modelo):
    chale: Chale
    origem: Origem
    entrada: date
    saida: date


class OcupacoesPorOrigem(_Modelo):
    fontes: list[SaudeDaFonte]
    ocupacoes: list[OcupacaoDoChale]
