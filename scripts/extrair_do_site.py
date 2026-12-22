"""Extrai do site publicado a tabela de preços e o motor de cálculo usado no teste de paridade.

    uv run python scripts/extrair_do_site.py ../maison-villetta/public_html

Lê a página /reservar/ e o JavaScript que ela carrega. Grava dados/precos.json e
tests/paridade/motor_do_site.mjs. Rode de novo sempre que os preços do site mudarem.
"""

import json
import re
import sys
from pathlib import Path

from reservas.dominio.precos import TabelaDePrecos

RAIZ = Path(__file__).resolve().parents[1]

# O bundle começa com as funções puras (datas e preços) e segue com o código da página, que depende
# do navegador. A primeira leitura do relógio marca a fronteira entre os dois.
FIM_DO_MOTOR = r"var \w+=new Date,"
CALCULAR_ESTADIA = r"function (\w+)\(e,t,n,i\)\{let a=e\.tarifas\[t\]"
MINIMO_DE_NOITES = r"function (\w+)\(e,t\)\{return \w+\(e,t\)\?\.minimoNoites"


def achar(padrao: str, texto: str, oque: str) -> re.Match[str]:
    achado = re.search(padrao, texto, re.DOTALL)
    if achado is None:
        sys.exit(f"Não encontrei {oque}. O site mudou e este script precisa ser revisto.")
    return achado


def main() -> None:
    site = Path(sys.argv[1])
    pagina = (site / "reservar/index.html").read_text("utf-8")

    tabela = achar(r'<script[^>]*id="tabela-de-precos"[^>]*>(.*?)</script>', pagina, "a tabela")[1]
    TabelaDePrecos.model_validate_json(tabela)
    (RAIZ / "dados/precos.json").write_text(
        json.dumps(json.loads(tabela), ensure_ascii=False, indent=2) + "\n", "utf-8", newline="\n"
    )

    endereco = achar(r'<script type="module" src="/([^"]+)"', pagina, "o JavaScript da página")[1]
    bundle = (site / endereco).read_text("utf-8")
    motor = bundle[: achar(FIM_DO_MOTOR, bundle, "o fim do motor").start()]
    calcular = achar(CALCULAR_ESTADIA, motor, "calcularEstadia")[1]
    minimo = achar(MINIMO_DE_NOITES, motor, "minimoDeNoites")[1]
    (RAIZ / "tests/paridade/motor_do_site.mjs").write_text(
        f"// Trecho do JavaScript publicado no site ({Path(endereco).name}).\n"
        "// Gerado por scripts/extrair_do_site.py. Não edite.\n"
        f"{motor}\nexport {{ {calcular} as calcularEstadia, {minimo} as minimoDeNoites }};\n",
        "utf-8",
        newline="\n",
    )
    print("dados/precos.json e tests/paridade/motor_do_site.mjs atualizados")


if __name__ == "__main__":
    main()
