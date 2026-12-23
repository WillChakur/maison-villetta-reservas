"""Grava o contrato da API em OpenAPI, de onde saem os tipos das telas.

uv run python scripts/contrato.py telas/contrato.json
"""

import json
import sys
from pathlib import Path

from reservas.config import Config
from reservas.main import criar_app

if __name__ == "__main__":
    app = criar_app(Config(url_do_banco="", numero_do_whatsapp=""))
    contrato = json.dumps(app.openapi(), ensure_ascii=False, indent=2)
    Path(sys.argv[1]).write_text(contrato, "utf-8")
