"""Datas no fuso da pousada. Uma estadia ocupa as noites de [entrada, saída)."""

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

FUSO = ZoneInfo("America/Sao_Paulo")
DIAS_DE_AGENDA = 366

_DIAS_DA_SEMANA = ("segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo")

type Relogio = Callable[[], datetime]


def agora() -> datetime:
    return datetime.now(FUSO).replace(microsecond=0)


@dataclass(frozen=True, slots=True)
class Estadia:
    entrada: date
    saida: date

    def __post_init__(self) -> None:
        if self.saida <= self.entrada:
            raise ValueError("a saída precisa ser depois da entrada")

    def __len__(self) -> int:
        return (self.saida - self.entrada).days

    def __iter__(self) -> Iterator[date]:
        return map(date.fromordinal, range(self.entrada.toordinal(), self.saida.toordinal()))


def dia_e_mes(dia: date) -> str:
    return f"{dia:%d/%m}"


def por_extenso(dia: date) -> str:
    return f"{_DIAS_DA_SEMANA[dia.weekday()]}, {dia:%d/%m/%Y}"


def contar(quantidade: int, singular: str, plural: str) -> str:
    return f"{quantidade} {singular if quantidade == 1 else plural}"
