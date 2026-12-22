"""Sorteia calendários e confere se a API ocupa as mesmas noites que o disponibilidade.php do site.

    docker run -d --rm --name php --network maison-villetta-reservas_default \\
        -v <site>/public_html/disponibilidade.php:/site/disponibilidade.php:ro \\
        -v ./scripts/calendarios_sorteados.php:/site/calendarios.php:ro \\
        php:8.4-cli-alpine php -S 0.0.0.0:8080 -t /site
    docker compose run --rm --use-aliases testes python scripts/comparar_com_php.py 300

O PHP e a API leem os mesmos calendários, servidos por este script na porta 9000.
"""

import asyncio
import os
import random
import sys
import threading
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import psycopg

from reservas.config import Fonte
from reservas.db import aplicar_esquema, criar_pool
from reservas.dominio.chales import Chale
from reservas.dominio.datas import DIAS_DE_AGENDA, agora
from reservas.dominio.pedidos import Origem
from reservas.repositorio import Repositorio
from reservas.sincronizacao import criar_cliente, sincronizar_tudo

PHP = "http://php:8080/disponibilidade.php"
NOMES = [
    "Reserved",
    "Airbnb (Not available)",
    "Airbnb (Indisponível)",
    "Indisponivel",
    "BLOQUEADO",
    "Reserva da Ana, not available",
    "Outro nome",
    "",
]
FUSOS = [
    "",
    ";TZID=America/Sao_Paulo",
    ';TZID="America/Sao_Paulo"',
    ";TZID=Europe/Lisbon",
    ";TZID=America/New_York",
    ";TZID=Asia/Tokyo",
    ";TZID=Fuso/Inventado",
]


def sortear_momento(sorteio: random.Random, campo: str, dia: date) -> str:
    if sorteio.random() < 0.5:
        return f"{campo};VALUE=DATE:{dia:%Y%m%d}"
    hora = f"T{sorteio.randrange(24):02}{sorteio.randrange(60):02}00"
    if sorteio.random() < 0.3:
        return f"{campo}:{dia:%Y%m%d}{hora}Z"
    return f"{campo}{sorteio.choice(FUSOS)}:{dia:%Y%m%d}{hora}"


def sortear_evento(sorteio: random.Random) -> list[str]:
    inicio = date.today() + timedelta(days=sorteio.randint(-20, 400))
    fim = inicio + timedelta(days=sorteio.choice([-1, 0, 1, 1, 2, 2, 3, 5, 14]))
    linhas = [f"SUMMARY{sorteio.choice(['', ';LANGUAGE=pt'])}:{sorteio.choice(NOMES)}"]
    if sorteio.random() < 0.95:
        linhas.append(sortear_momento(sorteio, "DTSTART", inicio))
    if sorteio.random() < 0.9:
        linhas.append(sortear_momento(sorteio, "DTEND", fim))
    if sorteio.random() < 0.9:
        linhas.append(f"UID:{sorteio.randrange(8)}@teste")
    if sorteio.random() < 0.3:
        linhas.append(f"STATUS:{sorteio.choice(['CANCELLED', 'CONFIRMED', 'cancelled'])}")
    sorteio.shuffle(linhas)
    if sorteio.random() < 0.2:
        linhas += ["BEGIN:VALARM", "TRIGGER:-P1D", "DESCRIPTION:Lembrete", "END:VALARM"]
    return ["BEGIN:VEVENT", *linhas, "END:VEVENT"]


def sortear_calendario(semente: str) -> bytes:
    sorteio = random.Random(semente)
    produtor = sorteio.choice(["-//Airbnb Inc//EN", "-//AIRBNB//", "-//Google Inc//EN", "-//X//"])
    linhas = ["BEGIN:VCALENDAR", f"PRODID:{produtor}"]
    for _ in range(sorteio.randint(0, 12)):
        linhas += sortear_evento(sorteio)
    quebra = sorteio.choice([b"\r\n", b"\n"])
    conteudo = b""
    for linha in [*linhas, "END:VCALENDAR"]:
        octetos = linha.encode()
        if sorteio.random() < 0.3 and len(octetos) > 2 and not linha.startswith(("BEGIN", "END")):
            corte = sorteio.randrange(1, len(octetos))
            octetos = octetos[:corte] + quebra + sorteio.choice([b" ", b"\t"]) + octetos[corte:]
        conteudo += octetos + quebra
    return conteudo


class Calendarios(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        corpo = sortear_calendario(self.path)
        self.send_response(200)
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def log_message(self, *_: object) -> None:
        pass


async def comparar(rodadas: int) -> int:
    servidor = os.environ["TEST_DATABASE_URL"]
    with psycopg.connect(servidor, autocommit=True) as conexao:
        conexao.execute("DROP DATABASE IF EXISTS comparacao_com_php WITH (FORCE)")
        conexao.execute("CREATE DATABASE comparacao_com_php")

    divergencias = noites = 0
    url = psycopg.conninfo.make_conninfo(servidor, dbname="comparacao_com_php")
    async with criar_pool(url) as pool, criar_cliente() as cliente:
        await aplicar_esquema(pool)
        for rodada in range(rodadas):
            fontes = [
                Fonte(chale, origem, f"http://testes:9000/{rodada}/{chale}/{origem}.ics")
                for chale in Chale
                for origem in (Origem.AIRBNB, Origem.GOOGLE)
            ]
            repositorio = Repositorio(pool, agora, fontes)
            await sincronizar_tudo(cliente, repositorio, fontes)
            hoje = agora().date()
            for chale in Chale:
                da_api = [
                    [primeira.isoformat(), saida.isoformat()]
                    for primeira, saida in await repositorio.periodos_ocupados(
                        chale, hoje, hoje + timedelta(days=DIAS_DE_AGENDA)
                    )
                ]
                resposta = await cliente.get(PHP, params={"chale": chale, "rodada": rodada})
                do_php = resposta.raise_for_status().json()["ocupado"]
                noites += sum(
                    (date.fromisoformat(b) - date.fromisoformat(a)).days for a, b in do_php
                )
                if da_api != do_php:
                    divergencias += 1
                    print(f"rodada {rodada}, {chale}\n  php {do_php}\n  api {da_api}")
    print(f"{rodadas * len(Chale)} agendas, {noites} noites ocupadas, {divergencias} divergências")
    return divergencias


if __name__ == "__main__":
    servidor = ThreadingHTTPServer(("0.0.0.0", 9000), Calendarios)  # noqa: S104
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    sys.exit(1 if asyncio.run(comparar(int(sys.argv[1]))) else 0)
