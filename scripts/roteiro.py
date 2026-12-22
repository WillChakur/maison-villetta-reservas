"""Percorre uma reserva inteira em uma API no ar e para no primeiro resultado errado.

    docker compose run --rm testes python scripts/roteiro.py http://api:8000

Usa os tokens locais do compose.yaml. Cria um pedido e cancela no fim, então não rode em produção.
"""

import os
import sys
from datetime import date, timedelta

import httpx

TOKEN_ADMIN = os.environ.get("ADMIN_TOKEN", "token-local-da-anfitria")
TOKEN_ICS = os.environ.get("ICS_TOKEN_PIEMONT", "token-local-piemont")
CHALE = "piemont"


def conferir(descricao: str, certo: bool, resposta: httpx.Response) -> None:
    print(f"{'ok ' if certo else 'ERRO'} {descricao}")
    if not certo:
        sys.exit(f"HTTP {resposta.status_code}\n{resposta.text}")


def noite_livre(ocupado: list[list[str]]) -> date:
    """Uma noite livre bem à frente, com a estadia mínima da maior temporada livre depois dela."""
    dia = date.today() + timedelta(days=60)
    while any(
        date.fromisoformat(a) < dia + timedelta(days=3) and dia < date.fromisoformat(b)
        for a, b in ocupado
    ):
        dia += timedelta(days=1)
    return dia


def main() -> None:
    api = httpx.Client(base_url=sys.argv[1], timeout=10)
    anfitria = {"Authorization": f"Bearer {TOKEN_ADMIN}"}
    calendario = f"/calendarios/{CHALE}/{TOKEN_ICS}.ics"

    r = api.get("/healthz")
    conferir("banco e agendas em dia", r.status_code == 200, r)

    r = api.get("/api/v1/disponibilidade", params={"chale": CHALE})
    conferir("agenda sincronizada", r.status_code == 200 and r.json()["agenda"], r)
    entrada = noite_livre(r.json()["ocupado"])
    saida = entrada + timedelta(days=3)
    estadia = {"chale": CHALE, "entrada": entrada.isoformat(), "saida": saida.isoformat()}

    r = api.get("/api/v1/cotacao", params=estadia)
    conferir("cotação com datas livres", r.status_code == 200 and r.json()["disponivel"], r)
    total = r.json()["total"]

    r = api.post("/api/v1/pedidos", json=estadia | {"pessoas": 2})
    conferir(
        "pré-reserva criada pelo valor cotado",
        r.is_success and r.json()["cotacao"]["total"] == total,
        r,
    )
    codigo = r.json()["codigo"]
    print(f"     {codigo}, {estadia['entrada']} a {estadia['saida']}, R$ {total}")

    r = api.post("/api/v1/pedidos", json=estadia | {"pessoas": 2})
    conferir("segundo pedido pelas mesmas datas recusado", r.status_code == 409, r)

    r = api.get("/api/v1/cotacao", params=estadia)
    conferir("datas aparecem ocupadas", not r.json()["disponivel"], r)

    r = api.get(calendario)
    conferir("Airbnb ainda não vê o pedido", r.status_code == 200 and codigo not in r.text, r)

    r = api.post(f"/api/v1/admin/pedidos/{codigo}/confirmar")
    conferir("confirmação sem token recusada", r.status_code == 401, r)

    r = api.post(f"/api/v1/admin/pedidos/{codigo}/confirmar", headers=anfitria)
    conferir("anfitriã confirma", r.is_success and r.json()["estado"] == "confirmada", r)

    r = api.get(calendario)
    conferir("Airbnb passa a ver a reserva", f"UID:{codigo}@" in r.text and "\r\n" in r.text, r)

    r = api.post(f"/api/v1/admin/pedidos/{codigo}/cancelar", headers=anfitria)
    conferir("anfitriã cancela", r.is_success and r.json()["estado"] == "cancelada", r)

    r = api.get("/api/v1/cotacao", params=estadia)
    conferir("datas livres de novo", r.json()["disponivel"], r)


if __name__ == "__main__":
    main()
