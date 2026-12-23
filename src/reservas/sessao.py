"""Entrada da anfitriã: confere a senha e assina o cookie da sessão.

Só usa a biblioteca padrão, para gerar o ADMIN_SENHA_SCRYPT sem instalar nada:

    python3 src/reservas/sessao.py
"""

import hashlib
import hmac
import re
import secrets
import sys
from datetime import datetime, timedelta
from getpass import getpass

DURACAO = timedelta(hours=12)
TAMANHO_MINIMO_DA_SENHA = 12

_RESUMO = re.compile(r"[0-9a-f]{32}:[0-9a-f]{128}")


def resumir_senha(senha: str) -> str:
    """O que vai para o servidor no lugar da senha: um sal sorteado e o resultado do scrypt."""
    sal = secrets.token_bytes(16)
    return f"{sal.hex()}:{_scrypt(senha, sal)}"


def e_resumo(valor: str) -> bool:
    return _RESUMO.fullmatch(valor) is not None


def senha_confere(senha: str, resumo: str) -> bool:
    sal, _, esperado = resumo.partition(":")
    return hmac.compare_digest(_scrypt(senha, bytes.fromhex(sal)), esperado)


def abrir_sessao(resumo: str, agora: datetime) -> str:
    """A hora em que a sessão vence, assinada.

    A chave da assinatura é o resumo da senha. Trocar a senha encerra todas as sessões.
    """
    vence = str(int((agora + DURACAO).timestamp()))
    return f"{vence}.{_assinar(vence, resumo)}"


def sessao_vale(sessao: str, resumo: str, agora: datetime) -> bool:
    vence, _, assinatura = sessao.partition(".")
    return (
        # Sem senha configurada a chave seria vazia, e qualquer um assinaria a própria sessão.
        bool(resumo)
        and hmac.compare_digest(assinatura.encode(), _assinar(vence, resumo).encode())
        and agora.timestamp() < int(vence)
    )


def _assinar(vence: str, resumo: str) -> str:
    return hmac.new(resumo.encode(), vence.encode(), hashlib.sha256).hexdigest()


def _scrypt(senha: str, sal: bytes) -> str:
    # Gasta 16 MiB por tentativa. É uma das configurações que a OWASP recomenda para senhas.
    return hashlib.scrypt(senha.encode(), salt=sal, n=2**14, r=8, p=5).hex()


if __name__ == "__main__":
    nova = getpass("Senha da anfitriã: ")
    if len(nova) < TAMANHO_MINIMO_DA_SENHA:
        sys.exit(f"Use pelo menos {TAMANHO_MINIMO_DA_SENHA} caracteres.")
    if nova != getpass("Repita a senha: "):
        sys.exit("As senhas são diferentes.")
    print(f"ADMIN_SENHA_SCRYPT={resumir_senha(nova)}")
