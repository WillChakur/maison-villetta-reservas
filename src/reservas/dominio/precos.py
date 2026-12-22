"""Tabela de preços e cálculo da estadia, com o mesmo resultado do site.

Todo valor é um inteiro em centavos. Este módulo não conhece HTTP nem banco de dados.
"""

import math
from collections import Counter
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
class Linha:
    rotulo: str
    noites: int
    diaria: int

    @property
    def subtotal(self) -> int:
        return self.noites * self.diaria


@dataclass(frozen=True, slots=True)
class Cotacao:
    linhas: tuple[Linha, ...]
    limpeza: int
    total: int
    sinal: int | None


def carregar_tabela(caminho: Path) -> TabelaDePrecos:
    return TabelaDePrecos.model_validate_json(caminho.read_bytes())


def calcular_estadia(tabela: TabelaDePrecos, chale: Chale, estadia: Estadia) -> Cotacao:
    noites_por_diaria = Counter(tabela.diaria_de(chale, noite) for noite in estadia)
    linhas = tuple(
        Linha(rotulo, noites, diaria) for (rotulo, diaria), noites in noites_por_diaria.items()
    )
    limpeza = tabela.tarifas[chale].limpeza
    total = sum(linha.subtotal for linha in linhas) + limpeza
    sinal = calcular_sinal(total, tabela.sinal) if tabela.sinal else None
    return Cotacao(linhas, limpeza, total, sinal)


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
