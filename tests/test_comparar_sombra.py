import json
import subprocess
import sys
import threading
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest

from reservas.config import RAIZ

AGENDAS = {
    "maison": [["2027-01-10", "2027-01-13"], ["2027-02-01", "2027-02-02"]],
    "villetta": [],
    "piemont": None,
}

type Publicar = Callable[[dict[str, Any]], str]


@pytest.fixture
def publicar() -> Iterator[Publicar]:
    """Põe no ar um endereço que responde com as agendas recebidas."""
    servidores = []

    def abrir(agendas: dict[str, Any]) -> str:
        class Agenda(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                chale = self.path.rpartition("=")[2]
                ocupado = agendas.get(chale)
                corpo = {"chale": chale, "agenda": ocupado is not None, "ocupado": ocupado}
                self.send_response(200 if chale in agendas else 503)
                self.end_headers()
                self.wfile.write(json.dumps(corpo).encode())

            def log_message(self, *_: object) -> None:
                pass

        servidor = ThreadingHTTPServer(("127.0.0.1", 0), Agenda)
        servidores.append(servidor)
        threading.Thread(target=servidor.serve_forever, daemon=True).start()
        return f"http://127.0.0.1:{servidor.server_port}/"

    yield abrir
    for servidor in servidores:
        servidor.shutdown()
        servidor.server_close()


def comparar(atual: str, nova: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-X", "utf8", RAIZ / "scripts/comparar_sombra.py", atual, nova],
        capture_output=True,
        encoding="utf-8",
        timeout=30,
    )


def test_agendas_iguais_saem_com_0(publicar: Publicar) -> None:
    resultado = comparar(publicar(AGENDAS), publicar(AGENDAS))

    assert resultado.returncode == 0, resultado.stdout
    assert "maison: iguais, 4 noites ocupadas" in resultado.stdout


def test_uma_noite_diferente_sai_com_1_e_diz_qual(publicar: Publicar) -> None:
    com_uma_noite_a_mais = AGENDAS | {"villetta": [["2027-03-05", "2027-03-06"]]}

    resultado = comparar(publicar(AGENDAS), publicar(com_uma_noite_a_mais))

    assert resultado.returncode == 1
    assert "2027-03-05 ocupada só na nova" in resultado.stdout
    assert "maison: iguais" in resultado.stdout
    assert "piemont: iguais" in resultado.stdout


def test_lado_que_nao_responde_sai_com_2(publicar: Publicar) -> None:
    sem_piemont = {"maison": AGENDAS["maison"], "villetta": []}

    assert comparar(publicar(AGENDAS), publicar(sem_piemont)).returncode == 2
