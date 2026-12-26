"""Copia do site publicado a tabela de preços e a conta usada no teste de paridade.

    uv run python scripts/extrair_do_site.py ../maison-villetta-mosaico/public_html

Grava dados/precos.json e tests/paridade/conta_do_site.mjs. Rode de novo sempre que a tabela ou a
conta do site mudarem.
"""

import json
import re
import sys
from pathlib import Path

from reservas.dominio.precos import TabelaDePrecos

RAIZ = Path(__file__).resolve().parents[1]


def main() -> None:
    site = Path(sys.argv[1])
    pagina = (site / "reservar/index.html").read_text("utf-8")
    bloco = re.search(r'<script[^>]*id="tabela-de-precos"[^>]*>(.*?)</script>', pagina, re.DOTALL)
    if bloco is None:
        sys.exit("Não encontrei a tabela. O site mudou e este script precisa ser revisto.")

    tabela = json.loads(bloco[1])
    # Uma cópia dos preços que este sistema publica em /api/v1/precos.
    del tabela["airbnb"]
    TabelaDePrecos.model_validate_json(json.dumps(tabela))
    (RAIZ / "dados/precos.json").write_text(
        json.dumps(tabela, ensure_ascii=False, indent=2) + "\n", "utf-8", newline="\n"
    )

    conta = (site / "arquivos/conta.js").read_text("utf-8")
    (RAIZ / "tests/paridade/conta_do_site.mjs").write_text(
        f"// Copiado do site por scripts/extrair_do_site.py. Não edite.\n{conta}",
        "utf-8",
        newline="\n",
    )
    print("dados/precos.json e tests/paridade/conta_do_site.mjs atualizados")


if __name__ == "__main__":
    main()
