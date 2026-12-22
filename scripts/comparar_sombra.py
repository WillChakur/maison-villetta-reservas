"""Compara a agenda do site em produção com a da API antes de trocar uma pela outra.

    uv run python scripts/comparar_sombra.py \\
        https://maisonvilleta.com.br/disponibilidade.php \\
        https://api.maisonvilleta.com.br/api/v1/disponibilidade

Sai com 0 se os três chalés são iguais, 1 se alguma noite difere e 2 se um lado não respondeu.
"""

import sys
from datetime import date
from typing import Any

import httpx

from reservas.dominio.chales import Chale
from reservas.dominio.datas import Estadia

IGUAIS, DIFERENTES, SEM_RESPOSTA = range(3)


def ler_agenda(cliente: httpx.Client, endereco: str, chale: Chale) -> list[Any] | None:
    """Os períodos ocupados, ou None se o chalé não tem agenda ligada."""
    corpo = cliente.get(endereco, params={"chale": chale}).raise_for_status().json()
    return corpo["ocupado"] if corpo["agenda"] else None


def noites(periodos: list[Any] | None) -> set[date]:
    return {
        noite
        for entrada, saida in periodos or []
        for noite in Estadia(date.fromisoformat(entrada), date.fromisoformat(saida))
    }


def main() -> int:
    atual, nova = sys.argv[1:]
    resultado = IGUAIS
    with httpx.Client(timeout=15) as cliente:
        for chale in Chale:
            try:
                da_atual, da_nova = (ler_agenda(cliente, e, chale) for e in (atual, nova))
            except (httpx.HTTPError, ValueError, KeyError) as erro:
                print(f"{chale}: sem resposta válida ({type(erro).__name__}: {erro})")
                return SEM_RESPOSTA
            if da_atual == da_nova:
                print(f"{chale}: iguais, {len(noites(da_atual))} noites ocupadas")
                continue
            resultado = DIFERENTES
            print(f"{chale}: diferentes\n  atual {da_atual}\n  nova  {da_nova}")
            for noite in sorted(noites(da_atual) ^ noites(da_nova)):
                print(f"  {noite} ocupada só na {'atual' if noite in noites(da_atual) else 'nova'}")
    return resultado


if __name__ == "__main__":
    sys.exit(main())
