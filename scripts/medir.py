"""Mede a API e imprime as tabelas de docs/medicoes.md. Leva cerca de um minuto.

    docker compose run --rm testes python scripts/medir.py

Sobe uma API própria, igual à de produção, com banco novo e 200 reservas por chalé. A carga sai do
mesmo computador, então os tempos não incluem rede.
"""

import asyncio
import json
import os
import secrets
import subprocess
import sys
import threading
import time
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from statistics import median

import httpx
import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo

from reservas.config import TABELA_DE_PRECOS, Fonte
from reservas.db import aplicar_esquema, criar_pool
from reservas.dominio.chales import Chale
from reservas.dominio.datas import DIAS_DE_AGENDA, Estadia, agora
from reservas.dominio.pedidos import Origem
from reservas.dominio.precos import PrecosDoAirbnb, calcular_estadia, carregar_tabela
from reservas.repositorio import Repositorio
from reservas.sincronizacao import criar_cliente, sincronizar_tudo

IP, PORTA = "127.0.0.1", 8100
EVENTOS = 200
RODADAS = 5
SEGUNDOS = 1.5
VISITANTES = 50
DISPUTAS = 10
HOJE = date.today()

type Conexao = tuple[asyncio.StreamReader, asyncio.StreamWriter]


def calendario() -> bytes:
    """Uma noite ocupada, uma livre: a agenda mais pesada, porque nenhum período se junta."""
    linhas = ["BEGIN:VCALENDAR", "PRODID:-//Airbnb Inc//EN"]
    for n in range(EVENTOS):
        entrada = HOJE + timedelta(days=2 * n)
        linhas += [
            "BEGIN:VEVENT",
            f"UID:{n}@medicao",
            f"DTSTART;VALUE=DATE:{entrada:%Y%m%d}",
            f"DTEND;VALUE=DATE:{entrada + timedelta(days=1):%Y%m%d}",
            "SUMMARY:Reserved",
            "END:VEVENT",
        ]
    return "\r\n".join([*linhas, "END:VCALENDAR", ""]).encode()


@contextmanager
def banco_novo() -> Iterator[str]:
    servidor = os.environ["TEST_DATABASE_URL"]
    nome = f"medicao_{secrets.token_hex(4)}"
    with psycopg.connect(servidor, autocommit=True) as conexao:
        conexao.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(nome)))
        yield make_conninfo(servidor, dbname=nome)
        conexao.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(nome)))


@contextmanager
def api_no_ar(url_do_banco: str) -> Iterator[int]:
    """Inicia o servidor com as opções do Dockerfile e devolve o número do processo.

    A Villetta fica sem agenda externa, para ter datas livres na disputa de pedidos.
    """
    corpo = calendario()

    class Agenda(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.end_headers()
            self.wfile.write(corpo)

        def log_message(self, *_: object) -> None:
            pass

    agendas = ThreadingHTTPServer((IP, 0), Agenda)
    threading.Thread(target=agendas.serve_forever, daemon=True).start()
    comando = "-m uvicorn --factory reservas.main:iniciar --no-access-log --host"
    ambiente = {
        "DATABASE_URL": url_do_banco,
        "WHATSAPP_NUMERO": "5511900000000",
        "ICAL_MAISON_AIRBNB": f"http://{IP}:{agendas.server_port}",
        "ICAL_PIEMONT_AIRBNB": f"http://{IP}:{agendas.server_port}",
    }
    processo = subprocess.Popen(  # noqa: S603
        [sys.executable, *comando.split(), IP, "--port", str(PORTA)],
        env=os.environ | ambiente,
        stderr=subprocess.DEVNULL,
    )
    try:
        esperar_agendas()
        yield processo.pid
    finally:
        processo.terminate()
        processo.wait(10)


def esperar_agendas() -> None:
    for _ in range(100):
        try:
            if httpx.get(f"http://{IP}:{PORTA}/healthz").status_code == 200:
                return
        except httpx.TransportError:
            pass
        time.sleep(0.1)
    sys.exit("a API não ficou pronta em 10 s")


async def requisitar(conexao: Conexao, pedido: bytes) -> int:
    """HTTP cru, porque uma biblioteca de cliente gastaria mais processador que a própria API."""
    leitor, escritor = conexao
    escritor.write(pedido)
    cabecalho = (await leitor.readuntil(b"\r\n\r\n")).lower()
    await leitor.readexactly(int(cabecalho.partition(b"content-length:")[2].split(b"\r\n")[0]))
    return int(cabecalho[9:12])


async def carregar(caminho: str, conexoes: int, segundos: float) -> tuple[list[float], int]:
    """Cada conexão pede de novo assim que recebe a resposta. Devolve os tempos e os erros."""
    pedido = f"GET {caminho} HTTP/1.1\r\nHost: {IP}\r\n\r\n".encode()
    tempos: list[float] = []
    status = Counter[int]()
    fim = time.perf_counter() + segundos

    async def visitante() -> None:
        conexao = await asyncio.open_connection(IP, PORTA)
        while (inicio := time.perf_counter()) < fim:
            status[await requisitar(conexao, pedido)] += 1
            tempos.append((time.perf_counter() - inicio) * 1000)
        conexao[1].close()

    await asyncio.gather(*(visitante() for _ in range(conexoes)))
    return sorted(tempos), status.total() - status[200]


def segundos_de_cpu(processo: int) -> float:
    campos = Path(f"/proc/{processo}/stat").read_text().rpartition(")")[2].split()
    return (int(campos[11]) + int(campos[12])) / os.sysconf("SC_CLK_TCK")


async def medir_rotas(processo: int) -> None:
    periodo = f"entrada={HOJE + timedelta(days=40)}&saida={HOJE + timedelta(days=47)}"
    cenarios = [
        (rota, caminho, conexoes)
        for rota, caminho, muitas in (
            ("/healthz", "/healthz", 50),
            ("disponibilidade", "/api/v1/disponibilidade?chale=maison", 30),
            ("cotacao", f"/api/v1/cotacao?chale=maison&{periodo}", 30),
        )
        for conexoes in (1, muitas)
    ]
    for _, caminho, conexoes in cenarios:
        await carregar(caminho, conexoes, 0.3)

    medidas: dict[tuple[str, int], list[tuple[float, ...]]] = {}
    for _ in range(RODADAS):
        for rota, caminho, conexoes in cenarios:
            antes = (segundos_de_cpu(processo), time.process_time(), time.perf_counter())
            tempos, erros = await carregar(caminho, conexoes, SEGUNDOS)
            da_api, da_carga, duracao = (
                depois - antes
                for depois, antes in zip(
                    (segundos_de_cpu(processo), time.process_time(), time.perf_counter()),
                    antes,
                    strict=True,
                )
            )
            medidas.setdefault((rota, conexoes), []).append(
                (
                    len(tempos) / duracao,
                    tempos[len(tempos) // 2],
                    tempos[int(len(tempos) * 0.95)],
                    da_api / duracao,
                    da_carga / duracao,
                    erros,
                )
            )

    print("| Rota | Conexões | req/s | p50 | p95 | p95 por rodada | CPU API | CPU carga | Erros |")
    print("| --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: |")
    for (rota, conexoes), rodadas in medidas.items():
        vazoes, p50s, p95s, cpus_da_api, cpus_da_carga, falhas = zip(*rodadas, strict=True)
        print(
            f"| `{rota}` | {conexoes} | {median(vazoes):.0f} | {median(p50s):.1f} ms "
            f"| {median(p95s):.1f} ms | {min(p95s):.1f} a {max(p95s):.1f} "
            f"| {median(cpus_da_api):.0%} | {median(cpus_da_carga):.0%} | {sum(falhas):.0f} |"
        )


async def disputar(rodada: int) -> tuple[Counter[int], float]:
    """50 visitantes, cada um com o seu IP, pedem as mesmas três noites no mesmo instante."""
    entrada = HOJE + timedelta(days=60 + 10 * rodada)
    estadia = {"entrada": f"{entrada}", "saida": f"{entrada + timedelta(days=3)}"}
    corpo = json.dumps({"chale": "villetta", "pessoas": 2} | estadia)
    pedido = (
        f"POST /api/v1/pedidos HTTP/1.1\r\nHost: {IP}\r\nContent-Type: application/json\r\n"
        f"Content-Length: {len(corpo)}\r\n\r\n{corpo}"
    ).encode()
    conexoes = await asyncio.gather(
        *(
            asyncio.open_connection(IP, PORTA, local_addr=(f"127.0.0.{n + 2}", 0))
            for n in range(VISITANTES)
        )
    )
    inicio = time.perf_counter()
    status = await asyncio.gather(*(requisitar(conexao, pedido) for conexao in conexoes))
    duracao = (time.perf_counter() - inicio) * 1000
    for _, escritor in conexoes:
        escritor.close()
    return Counter(status), duracao


async def medir_disputas() -> None:
    resultados = [await disputar(rodada) for rodada in range(DISPUTAS)]
    placar = Counter(tuple(sorted(status.items())) for status, _ in resultados)
    tempos = [duracao for _, duracao in resultados]
    print(f"\n{VISITANTES} pedidos simultâneos pelas mesmas noites, {DISPUTAS} disputas:")
    for respostas, vezes in placar.items():
        print(f"- {vezes} vezes: " + ", ".join(f"{n} x HTTP {status}" for status, n in respostas))
    print(f"- da largada até a última resposta: {median(tempos):.0f} ms, pior {max(tempos):.0f} ms")


async def medir_sincronizacao(url_do_banco: str) -> None:
    corpo = calendario()
    fontes = [Fonte(chale, Origem.AIRBNB, f"https://agenda.test/{chale}") for chale in Chale]
    sem_rede = httpx.MockTransport(lambda _: httpx.Response(200, content=corpo))
    tempos: dict[str, list[float]] = {"tudo novo": [], "nada mudou": []}
    async with criar_pool(url_do_banco) as pool, criar_cliente(sem_rede) as cliente:
        await aplicar_esquema(pool)
        repositorio = Repositorio(pool, agora, fontes)
        for _ in range(10):
            for medidas in tempos.values():
                inicio = time.perf_counter()
                await sincronizar_tudo(cliente, repositorio, fontes)
                medidas.append((time.perf_counter() - inicio) * 1000)
            periodos = await repositorio.periodos_ocupados(
                Chale.PIEMONT, HOJE, HOJE + timedelta(days=DIAS_DE_AGENDA)
            )
            assert len(periodos) == DIAS_DE_AGENDA // 2
            async with pool.connection() as conexao:
                await conexao.execute("TRUNCATE ocupacoes, fontes_calendario")
    print(f"\nSincronização de {len(fontes)} calendários com {EVENTOS} reservas, sem a rede:")
    for caso, medidas in tempos.items():
        print(f"- {caso}: {median(medidas):.0f} ms, de {min(medidas):.0f} a {max(medidas):.0f}")


def medir_cotacoes() -> None:
    tabela = carregar_tabela(TABELA_DE_PRECOS)
    pedidos = [
        (chale, Estadia(entrada, entrada + timedelta(days=1 + n % 7)))
        for n in range(10_000)
        for chale in [list(Chale)[n % 3]]
        for entrada in [HOJE + timedelta(days=n % 350)]
    ]
    tempos = []
    for _ in range(RODADAS):
        inicio = time.perf_counter()
        for chale, estadia in pedidos:
            calcular_estadia(tabela, PrecosDoAirbnb({}), chale, estadia, HOJE)
        tempos.append((time.perf_counter() - inicio) * 1000)
    print(
        f"\n{len(pedidos):_} cotações em memória, sem banco: {median(tempos):.0f} ms, "
        f"de {min(tempos):.0f} a {max(tempos):.0f}"
    )


async def main() -> None:
    with banco_novo() as url_do_banco:
        await medir_sincronizacao(url_do_banco)
        medir_cotacoes()
        with api_no_ar(url_do_banco) as processo:
            await medir_disputas()
            print()
            await medir_rotas(processo)


if __name__ == "__main__":
    asyncio.run(main())
