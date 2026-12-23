"""Leitura e escrita de calendários iCal (RFC 5545).

Os calendários de fora trazem dados de hóspedes: o do Airbnb tem o link da reserva e o final do
telefone, e o do Google pode ter nomes. Daqui só saem o identificador do evento e as datas.
"""

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from reservas.dominio.datas import FUSO, Estadia

DOMINIO = "maisonvilleta.com.br"

_LINHA_CONTINUADA = re.compile(rb"\r?\n[ \t]")
_EVENTO = re.compile(r"BEGIN:VEVENT(.*?)END:VEVENT", re.DOTALL)
_PROPRIEDADE = re.compile(
    r"^([A-Z0-9-]+)((?:;[^:\r\n]*)?):([^\r\n]*)", re.MULTILINE | re.IGNORECASE
)
_MOMENTO = re.compile(r"(\d{8})(?:T(\d{6})(Z?))?\s*")
_FUSO_DO_MOMENTO = re.compile(r'TZID="?([^;:"]+)', re.IGNORECASE)
_BLOQUEIO_DO_AIRBNB = re.compile(r"not available|indispon[ií]vel|bloquead", re.IGNORECASE)


class CalendarioInvalido(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class EventoExterno:
    uid: str
    estadia: Estadia


@dataclass(frozen=True, slots=True)
class EventoProprio:
    codigo: str
    resumo: str
    estadia: Estadia
    atualizado_em: datetime


@dataclass(frozen=True, slots=True)
class _Propriedade:
    parametros: str
    valor: str


def ler_calendario(conteudo: bytes) -> list[EventoExterno]:
    """As reservas de um calendário do Airbnb, do Booking ou do Google.

    No Airbnb, bloqueio feito à mão não é reserva: a data continua aberta para reserva direta.
    O Booking dá o mesmo nome às duas coisas, então nele tudo conta. Qualquer outro nome de evento
    também conta como reserva, para errar sempre do lado seguro.
    """
    if b"BEGIN:VCALENDAR" not in conteudo or b"END:VCALENDAR" not in conteudo:
        raise CalendarioInvalido("a resposta não é um calendário iCal completo")

    # Em bytes, porque a quebra de linha pode cair no meio de uma letra acentuada.
    texto = _LINHA_CONTINUADA.sub(b"", conteudo).decode("utf-8", errors="replace")
    do_airbnb = "airbnb" in _propriedades(texto)["PRODID"].valor.lower()

    vezes_por_uid = Counter[str]()
    eventos = []
    for trecho in _EVENTO.findall(texto):
        evento = _propriedades(trecho)
        if evento["STATUS"].valor.strip().upper() == "CANCELLED":
            continue
        if do_airbnb and _BLOQUEIO_DO_AIRBNB.search(evento["SUMMARY"].valor):
            continue
        estadia = _estadia(evento)
        if estadia is None:
            continue
        # O Google repete o UID nas ocorrências alteradas de um evento. Todas precisam entrar.
        uid = evento["UID"].valor.strip() or "sem-uid"
        vezes_por_uid[uid] += 1
        repeticao = vezes_por_uid[uid]
        eventos.append(EventoExterno(uid if repeticao == 1 else f"{uid}#{repeticao}", estadia))
    return eventos


class _Propriedades(dict[str, _Propriedade]):
    def __missing__(self, nome: str) -> _Propriedade:
        return _Propriedade("", "")


def _propriedades(trecho: str) -> _Propriedades:
    propriedades = _Propriedades()
    for nome, parametros, valor in _PROPRIEDADE.findall(trecho):
        propriedades.setdefault(nome.upper(), _Propriedade(parametros, valor))
    return propriedades


def _estadia(evento: _Propriedades) -> Estadia | None:
    inicio = _dia(evento["DTSTART"])
    if inicio is None:
        return None
    fim = _dia(evento["DTEND"])
    if fim is None or fim <= inicio:
        fim = inicio + timedelta(days=1)
    return Estadia(inicio, fim)


def _dia(propriedade: _Propriedade) -> date | None:
    """O dia no fuso da pousada. Um horário em UTC ou em outro fuso pode cair no dia anterior."""
    achado = _MOMENTO.fullmatch(propriedade.valor)
    if achado is None:
        return None
    dia, hora, utc = achado.groups()
    try:
        if hora is None:
            return datetime.strptime(dia, "%Y%m%d").date()
        momento = datetime.strptime(dia + hora, "%Y%m%d%H%M%S")
    except ValueError:
        return None
    fuso = UTC if utc else _fuso(propriedade.parametros)
    return momento.replace(tzinfo=fuso).astimezone(FUSO).date()


def _fuso(parametros: str) -> ZoneInfo:
    achado = _FUSO_DO_MOMENTO.search(parametros)
    try:
        return ZoneInfo(achado[1]) if achado else FUSO
    except (ZoneInfoNotFoundError, ValueError, OSError):
        return FUSO


def gerar_calendario(eventos: Iterable[EventoProprio]) -> str:
    """O calendário que o Airbnb importa para fechar as datas das reservas e dos bloqueios."""
    linhas = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Nuvi//Maison Villetta Reservas Diretas//PT",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
    ]
    for evento in eventos:
        linhas += [
            "BEGIN:VEVENT",
            f"UID:{evento.codigo}@{DOMINIO}",
            f"DTSTAMP:{evento.atualizado_em.astimezone(UTC):%Y%m%dT%H%M%SZ}",
            f"DTSTART;VALUE=DATE:{evento.estadia.entrada:%Y%m%d}",
            f"DTEND;VALUE=DATE:{evento.estadia.saida:%Y%m%d}",
            f"SUMMARY:{evento.resumo}",
            "END:VEVENT",
        ]
    linhas.append("END:VCALENDAR")
    return "\r\n".join(linhas) + "\r\n"
