"""Preços das noites e cálculo da estadia, com o mesmo resultado do site.

Todo valor é um inteiro em centavos. Este módulo não conhece HTTP nem banco de dados.
"""

import math
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from functools import cached_property
from itertools import pairwise
from pathlib import Path
from typing import Annotated, Self

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator
from pydantic.alias_generators import to_camel

from reservas.dominio.chales import Chale
from reservas.dominio.datas import Estadia

SEXTA_E_SABADO = (5, 6)
# A partir de quantas noites o Airbnb dá o desconto semanal.
NOITES_DA_SEMANA = 7


def _reais_para_centavos(valor: object) -> int:
    if isinstance(valor, bool) or not isinstance(valor, int | float):
        raise ValueError("o preço precisa ser um número em reais")
    centavos = Decimal(str(valor)) * 100
    if centavos % 1 != 0:
        raise ValueError("o preço não pode ter fração de centavo")
    return int(centavos)


Preco = Annotated[int, BeforeValidator(_reais_para_centavos), Field(gt=0)]
Taxa = Annotated[int, BeforeValidator(_reais_para_centavos), Field(ge=0)]


class _Modelo(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", alias_generator=to_camel)


class Tarifa(_Modelo):
    diaria: Preco
    fim_de_semana: Preco | None = None


class TarifaNormal(Tarifa):
    limpeza: Taxa


class Temporada(_Modelo):
    nome: Annotated[str, Field(min_length=1)]
    de: date
    ate: date
    tarifas: dict[Chale, Tarifa]
    minimo_noites: Annotated[int, Field(ge=1)] | None = None


class TabelaDePrecos(_Modelo):
    tarifas: dict[Chale, TarifaNormal]
    minimo_noites: Annotated[int, Field(ge=1)]
    temporadas: tuple[Temporada, ...]
    sinal: Annotated[float, Field(gt=0, le=1)] | None = None

    @model_validator(mode="after")
    def _conferir(self) -> Self:
        if faltando := set(Chale) - self.tarifas.keys():
            raise ValueError(f"faltam tarifas para: {', '.join(sorted(faltando))}")
        for temporada in self.temporadas:
            if temporada.ate < temporada.de:
                raise ValueError(f"a temporada {temporada.nome} termina antes de começar")
        for anterior, seguinte in pairwise(sorted(self.temporadas, key=lambda t: t.de)):
            if seguinte.de <= anterior.ate:
                raise ValueError(f"as temporadas {anterior.nome} e {seguinte.nome} se sobrepõem")
        return self

    @cached_property
    def _temporada_da_noite(self) -> dict[date, Temporada]:
        return {
            temporada.de + timedelta(days=n): temporada
            for temporada in self.temporadas
            for n in range((temporada.ate - temporada.de).days + 1)
        }

    def minimo_de_noites(self, entrada: date) -> int:
        temporada = self._temporada_da_noite.get(entrada)
        if temporada and temporada.minimo_noites:
            return temporada.minimo_noites
        return self.minimo_noites

    def diaria_de(self, chale: Chale, noite: date) -> tuple[str, int]:
        """Rótulo e valor da diária de uma noite."""
        temporada = self._temporada_da_noite.get(noite)
        da_temporada = temporada.tarifas.get(chale) if temporada else None
        tarifa = da_temporada or self.tarifas[chale]

        partes = [temporada.nome] if temporada and da_temporada else []
        valor = tarifa.diaria
        if tarifa.fim_de_semana is not None:
            if noite.isoweekday() in SEXTA_E_SABADO:
                partes.append("sexta e sábado")
                valor = tarifa.fim_de_semana
            else:
                partes.append("domingo a quinta")
        return ", ".join(partes), valor


@dataclass(frozen=True, slots=True)
class Descontos:
    """Os do anúncio no Airbnb, em porcento. Zero é sem desconto."""

    semana: int = 0
    ultima_hora: int = 0
    dias_da_ultima_hora: int = 14

    def da_noite(self, noite: date, hoje: date) -> int:
        """O de última hora, se a noite já está perto."""
        perto = noite <= hoje + timedelta(days=self.dias_da_ultima_hora)
        return self.ultima_hora if perto else 0


@dataclass(frozen=True, slots=True)
class PrecosDoAirbnb:
    """As noites de um chalé que custam o mesmo que no Airbnb, antes dos descontos."""

    noites: Mapping[date, int]
    descontos: Descontos = Descontos()

    def de_hoje(self, noite: date, hoje: date) -> int | None:
        """O valor que o calendário do Airbnb mostra hoje para a noite."""
        cheio = self.noites.get(noite)
        return None if cheio is None else _descontar(cheio, self.descontos.da_noite(noite, hoje))


@dataclass(frozen=True, slots=True)
class Linha:
    rotulo: str
    noites: int
    diaria: int
    subtotal: int


@dataclass(frozen=True, slots=True)
class Desconto:
    nome: str
    rotulo: str
    valor: int


@dataclass(frozen=True, slots=True)
class Cotacao:
    linhas: tuple[Linha, ...]
    desconto: Desconto | None
    limpeza: int
    total: int
    sinal: int | None


def carregar_tabela(caminho: Path) -> TabelaDePrecos:
    return TabelaDePrecos.model_validate_json(caminho.read_bytes())


def copiar_do_airbnb(
    noites: Estadia,
    preco: int,
    no_fim_de_semana: int | None,
    descontos: Descontos,
    hoje: date,
) -> dict[date, int]:
    """O preço cheio de cada noite, a partir do valor que o calendário do Airbnb mostra hoje.

    Ele já mostra as noites próximas com o desconto de última hora. Guardar o valor como está daria
    o desconto duas vezes.
    """

    def cheio(noite: date) -> int:
        fim_de_semana = noite.isoweekday() in SEXTA_E_SABADO
        visto = no_fim_de_semana if fim_de_semana and no_fim_de_semana else preco
        return _dividir(visto * 100, 100 - descontos.da_noite(noite, hoje))

    return {noite: cheio(noite) for noite in noites}


def calcular_estadia(
    tabela: TabelaDePrecos, airbnb: PrecosDoAirbnb, chale: Chale, estadia: Estadia, hoje: date
) -> Cotacao:
    """As noites copiadas do Airbnb seguem a conta de lá, e as outras, a tabela do site."""
    copiadas = {noite: airbnb.noites[noite] for noite in estadia if noite in airbnb.noites}
    da_tabela = Counter(tabela.diaria_de(chale, n) for n in estadia if n not in copiadas)
    linhas = [
        Linha(rotulo, noites, diaria, noites * diaria)
        for (rotulo, diaria), noites in da_tabela.items()
    ]
    desconto = None
    if copiadas:
        cheio = _somar(copiadas, {})
        rotulo = "valor médio da noite" if len(copiadas) > 1 else ""
        media = _dividir(cheio, len(copiadas))
        linhas.insert(0, Linha(rotulo, len(copiadas), media, cheio))
        desconto = _desconto_do_airbnb(
            copiadas, cheio, airbnb.descontos, hoje, estadia_inteira=not da_tabela
        )

    limpeza = tabela.tarifas[chale].limpeza
    total = sum(linha.subtotal for linha in linhas) + limpeza - (desconto.valor if desconto else 0)
    sinal = calcular_sinal(total, tabela.sinal) if tabela.sinal else None
    return Cotacao(tuple(linhas), desconto, limpeza, total, sinal)


def _desconto_do_airbnb(
    noites: Mapping[date, int],
    cheio: int,
    descontos: Descontos,
    hoje: date,
    *,
    estadia_inteira: bool,
) -> Desconto | None:
    """O de semana vale para a estadia inteira e toma o lugar do de última hora."""
    if descontos.semana and estadia_inteira and len(noites) >= NOITES_DA_SEMANA:
        return Desconto(
            "Desconto de estadia longa",
            f"{descontos.semana}% a partir de {NOITES_DA_SEMANA} noites",
            cheio - _somar(noites, dict.fromkeys(noites, descontos.semana)),
        )
    de_ultima_hora = {noite: descontos.da_noite(noite, hoje) for noite in noites}
    if any(de_ultima_hora.values()):
        return Desconto(
            "Desconto de última hora",
            f"{descontos.ultima_hora}% nas noites dos próximos "
            f"{descontos.dias_da_ultima_hora} dias",
            cheio - _somar(noites, de_ultima_hora),
        )
    return None


def _somar(noites: Mapping[date, int], porcento: Mapping[date, int]) -> int:
    """Desconta noite por noite e arredonda o total para o real de cima, como o Airbnb."""
    total = sum(_descontar(preco, porcento.get(noite, 0)) for noite, preco in noites.items())
    return -(-total // 100) * 100


def _descontar(centavos: int, porcento: int) -> int:
    return _dividir(centavos * (100 - porcento), 100)


def _dividir(valor: int, por: int) -> int:
    """Divide e arredonda o meio para cima, como o Math.round do navegador."""
    return (2 * valor + por) // (2 * por)


def calcular_sinal(total: int, fracao: float) -> int:
    """Repete a conta em ponto flutuante do navegador: Math.round(total * fracao * 100) / 100.

    Um Decimal com ROUND_HALF_UP parece mais correto, mas o hóspede veria no site um sinal 1 centavo
    diferente do gravado aqui (R$ 0,29 pela metade dá 14 centavos no navegador e 15 no Decimal).
    """
    centavos = total / 100 * fracao * 100
    piso = math.floor(centavos)
    return piso + (centavos - piso >= 0.5)


def em_reais(centavos: int) -> int | float:
    return centavos // 100 if centavos % 100 == 0 else centavos / 100


def formatar_reais(centavos: int) -> str:
    reais, resto = divmod(centavos, 100)
    milhares = f"{reais:,}".replace(",", ".")
    return f"R$ {milhares},{resto:02}" if resto else f"R$ {milhares}"
