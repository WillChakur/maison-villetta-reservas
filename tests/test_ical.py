from datetime import date, datetime
from pathlib import Path

import pytest

from reservas.dominio.datas import FUSO, Estadia
from reservas.dominio.ical import (
    CalendarioInvalido,
    EventoExterno,
    EventoProprio,
    gerar_calendario,
    ler_calendario,
)

FIXTURES = Path(__file__).parent / "fixtures"


def ler(nome: str) -> dict[str, tuple[str, str]]:
    eventos = ler_calendario((FIXTURES / nome).read_bytes())
    return {
        evento.uid: (evento.estadia.entrada.isoformat(), evento.estadia.saida.isoformat())
        for evento in eventos
    }


def test_airbnb_ignora_bloqueios_e_canceladas_e_conta_nome_desconhecido() -> None:
    assert ler("airbnb_reservas_e_bloqueios.ics") == {
        "reserva-1@airbnb.com": ("2027-01-15", "2027-01-18"),
        "reserva-2@airbnb.com": ("2027-02-10", "2027-02-12"),
    }


def test_booking_conta_tudo_porque_reserva_e_bloqueio_tem_o_mesmo_nome() -> None:
    assert ler("booking_reservas.ics") == {
        "reserva-1@booking.com": ("2027-01-20", "2027-01-23"),
        "reserva-2@booking.com": ("2027-02-13", "2027-02-17"),
    }


def test_google_conta_todo_evento_e_nao_perde_ocorrencia_com_uid_repetido() -> None:
    assert ler("google_diretas.ics") == {
        "direta-1@google.com": ("2027-03-05", "2027-03-07"),
        "serie@google.com": ("2027-03-10", "2027-03-12"),
        "serie@google.com#2": ("2027-03-20", "2027-03-21"),
    }


def test_horarios_viram_noites_no_fuso_da_pousada() -> None:
    assert ler("linhas_dobradas_fuso.ics") == {
        "utc@google.com": ("2027-04-01", "2027-04-04"),
        "lisboa@google.com": ("2027-04-09", "2027-04-12"),
        "dobrada-com-nome-longo@google.com": ("2027-04-20", "2027-04-21"),
        "sem-fim@google.com": ("2027-04-25", "2027-04-26"),
    }


def test_nenhum_dado_do_hospede_sai_da_leitura() -> None:
    airbnb = (FIXTURES / "airbnb_reservas_e_bloqueios.ics").read_bytes()
    google = (FIXTURES / "google_diretas.ics").read_bytes()
    assert b"Phone Number" in airbnb
    assert "Hóspede Fictício".encode() in google

    lidos = repr([ler_calendario(airbnb), ler_calendario(google)])

    for pessoal in ("Phone", "0000", "HMFICTICIO", "Fictício", "example.com"):
        assert pessoal not in lidos


def test_quebra_de_linha_no_meio_de_uma_letra_acentuada() -> None:
    airbnb = (FIXTURES / "airbnb_reservas_e_bloqueios.ics").read_bytes()
    partido = airbnb.replace("Indisponível".encode(), b"Indispon\xc3\r\n \xadvel")
    assert partido != airbnb

    assert ler_calendario(partido) == ler_calendario(airbnb)


@pytest.mark.parametrize(
    "conteudo",
    [
        b"",
        b"<html>Entre na sua conta</html>",
        b"BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nDTSTART;VALUE=DATE:20270115\r\n",
    ],
    ids=["vazio", "pagina-de-login", "cortado-no-meio"],
)
def test_resposta_que_nao_e_calendario_completo_e_recusada(conteudo: bytes) -> None:
    with pytest.raises(CalendarioInvalido):
        ler_calendario(conteudo)


def test_calendario_sem_eventos_e_valido() -> None:
    assert ler_calendario(b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nEND:VCALENDAR\r\n") == []


def test_calendario_gerado_segue_a_rfc_e_volta_igual_na_leitura() -> None:
    estadia = Estadia(date(2027, 1, 15), date(2027, 1, 18))
    momento = datetime(2027, 1, 10, 14, 20, tzinfo=FUSO)

    texto = gerar_calendario([EventoProprio("MV-7K2Q", "Reserva direta", estadia, momento)])

    assert texto.split("\r\n") == [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Nuvi//Maison Villetta Reservas Diretas//PT",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "BEGIN:VEVENT",
        "UID:MV-7K2Q@maisonvilleta.com.br",
        "DTSTAMP:20270110T172000Z",
        "DTSTART;VALUE=DATE:20270115",
        "DTEND;VALUE=DATE:20270118",
        "SUMMARY:Reserva direta",
        "END:VEVENT",
        "END:VCALENDAR",
        "",
    ]
    assert ler_calendario(texto.encode()) == [
        EventoExterno("MV-7K2Q@maisonvilleta.com.br", estadia)
    ]
