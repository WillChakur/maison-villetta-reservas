"""Serve agendas inventadas do Airbnb, do Booking e do Google, com datas a partir de hoje.

O compose.yaml usa este servidor para a API ter o que sincronizar sem nenhum link real.
"""

from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

AIRBNB = "-//Airbnb Inc//Hosting Calendar 1.0//EN"
BOOKING = "-//admin.booking.com//Exemplo//EN"
GOOGLE = "-//Google Inc//Google Calendar 70.9054//EN"

# (dias a partir de hoje, noites, nome do evento)
AGENDAS = {
    "/maison/airbnb.ics": (
        AIRBNB,
        [
            (3, 2, "Reserved"),
            (5, 3, "Reserved"),
            (20, 4, "Airbnb (Not available)"),
            (40, 2, "Reserved"),
        ],
    ),
    "/maison/google.ics": (GOOGLE, [(12, 2, "Reserva direta"), (40, 2, "Mesma estadia")]),
    "/villetta/airbnb.ics": (AIRBNB, [(1, 4, "Reserved"), (30, 7, "Reserved")]),
    "/villetta/booking.ics": (BOOKING, [(21, 5, "CLOSED - Not available")]),
    "/piemont/airbnb.ics": (AIRBNB, [(9, 2, "Reserved")]),
}


def montar(caminho: str, hoje: date) -> str:
    produtor, eventos = AGENDAS[caminho]
    linhas = ["BEGIN:VCALENDAR", "VERSION:2.0", f"PRODID:{produtor}"]
    for numero, (dias, noites, nome) in enumerate(eventos):
        entrada = hoje + timedelta(days=dias)
        linhas += [
            "BEGIN:VEVENT",
            f"UID:exemplo-{numero}{caminho.replace('/', '-')}",
            f"DTSTART;VALUE=DATE:{entrada:%Y%m%d}",
            f"DTEND;VALUE=DATE:{entrada + timedelta(days=noites):%Y%m%d}",
            f"SUMMARY:{nome}",
            "END:VEVENT",
        ]
    return "\r\n".join([*linhas, "END:VCALENDAR", ""])


class Agendas(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path not in AGENDAS:
            self.send_error(404)
            return
        corpo = montar(self.path, date.today()).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/calendar; charset=utf-8")
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8001), Agendas).serve_forever()  # noqa: S104
