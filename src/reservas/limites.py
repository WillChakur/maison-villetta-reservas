import time
from collections import Counter
from collections.abc import Callable
from ipaddress import IPv6Address, ip_address, ip_network


class LimitePorVisitante:
    """Conta tentativas por endereço em janelas fixas. Vive na memória de um único processo."""

    def __init__(
        self, maximo: int, janela: int, relogio: Callable[[], float] = time.monotonic
    ) -> None:
        self._maximo = maximo
        self._janela = janela
        self._relogio = relogio
        self._janela_atual = -1
        self._tentativas: Counter[str] = Counter()

    def segundos_de_espera(self, ip: str) -> int:
        """Registra uma tentativa. Devolve 0 se ela pode seguir."""
        instante = int(self._relogio())
        janela, decorridos = divmod(instante, self._janela)
        if janela != self._janela_atual:
            self._janela_atual = janela
            self._tentativas.clear()

        visitante = _visitante(ip)
        self._tentativas[visitante] += 1
        return self._janela - decorridos if self._tentativas[visitante] > self._maximo else 0


def _visitante(ip: str) -> str:
    """Em IPv6 cada casa recebe um bloco /64 inteiro, então o bloco é que identifica o visitante."""
    try:
        endereco = ip_address(ip)
    except ValueError:
        return ip
    if isinstance(endereco, IPv6Address) and endereco.ipv4_mapped is None:
        return str(ip_network((endereco, 64), strict=False))
    return ip
