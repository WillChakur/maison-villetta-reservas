"""Regras das reservas diretas e dos bloqueios: prazo, datas, código e mensagem do WhatsApp."""

import secrets
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import StrEnum
from urllib.parse import quote

from reservas.dominio.chales import Chale
from reservas.dominio.datas import DIAS_DE_AGENDA, Estadia, contar, dia_e_mes, por_extenso
from reservas.dominio.precos import TabelaDePrecos, formatar_reais

PRAZO_DO_SINAL = timedelta(minutes=30)
TEMPO_NA_LISTA = timedelta(days=7)
# Fora disso, faltou ou sobrou um número na digitação.
MENOR_PRECO, MAIOR_PRECO = 100_00, 5_000_00

# Sem 0, O, 1, I e L, que se confundem quando alguém lê o código em voz alta.
LETRAS_DO_CODIGO = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"


class Origem(StrEnum):
    AIRBNB = "airbnb"
    BOOKING = "booking"
    GOOGLE = "google"
    DIRETA = "direta"
    BLOQUEIO = "bloqueio"


class Estado(StrEnum):
    AGUARDANDO_SINAL = "aguardando_sinal"
    CONFIRMADA = "confirmada"
    CANCELADA = "cancelada"
    EXPIRADA = "expirada"


@dataclass(frozen=True, slots=True)
class Pedido:
    """Um pedido do hóspede, uma reserva anotada pela anfitriã ou um bloqueio.

    Só o pedido do hóspede tem pessoas e preço.
    """

    codigo: str
    origem: Origem
    chale: Chale
    estadia: Estadia
    estado: Estado
    pessoas: int | None
    total: int | None
    sinal: int | None
    criado_em: datetime
    expira_em: datetime | None


@dataclass(frozen=True, slots=True)
class Ocupacao:
    """Noites em que um chalé não está livre. A origem é o canal da reserva, ou um bloqueio."""

    chale: Chale
    origem: Origem
    estadia: Estadia


class RegraViolada(ValueError):
    def __init__(self, codigo: str, mensagem: str) -> None:
        super().__init__(mensagem)
        self.codigo = codigo
        self.mensagem = mensagem


def validar_periodo(entrada: date, saida: date, hoje: date) -> Estadia:
    """As datas precisam caber na agenda. Vale também para o que a anfitriã marca."""
    ultima_saida = hoje + timedelta(days=DIAS_DE_AGENDA)
    ultima_entrada = ultima_saida - timedelta(days=1)

    if entrada < hoje:
        raise RegraViolada("entrada_no_passado", "A entrada precisa ser de hoje em diante.")
    if entrada > ultima_entrada:
        raise RegraViolada(
            "fora_da_agenda",
            f"A agenda vai até {por_extenso(ultima_entrada)}. Escolha uma entrada até lá.",
        )
    if saida <= entrada:
        raise RegraViolada("saida_antes_da_entrada", "A saída precisa ser depois da entrada.")
    if saida > ultima_saida:
        raise RegraViolada("fora_da_agenda", f"A agenda vai até {por_extenso(ultima_saida)}.")
    return Estadia(entrada, saida)


def validar_preco(preco: int) -> None:
    if not MENOR_PRECO <= preco <= MAIOR_PRECO:
        menor, maior = formatar_reais(MENOR_PRECO), formatar_reais(MAIOR_PRECO)
        raise RegraViolada("preco_fora_do_comum", f"O preço da noite vai de {menor} a {maior}.")


def validar_estadia(entrada: date, saida: date, hoje: date, tabela: TabelaDePrecos) -> Estadia:
    """Aplica as mesmas regras, na mesma ordem e com as mesmas mensagens da página /reservar/."""
    estadia = validar_periodo(entrada, saida, hoje)
    minimo = tabela.minimo_de_noites(entrada)
    if len(estadia) < minimo:
        raise RegraViolada(
            "estadia_minima",
            f"Para entrada em {dia_e_mes(entrada)}, "
            f"a estadia mínima é de {contar(minimo, 'noite', 'noites')}.",
        )
    return estadia


def gerar_codigo() -> str:
    return "MV-" + "".join(secrets.choice(LETRAS_DO_CODIGO) for _ in range(4))


def link_do_whatsapp(numero: str, pedido: Pedido) -> str:
    assert pedido.pessoas
    assert pedido.total
    estadia = pedido.estadia
    mensagem = (
        f"Olá! Gostaria de reservar o {pedido.chale.nome} de {por_extenso(estadia.entrada)}, "
        f"a {por_extenso(estadia.saida)} ({contar(len(estadia), 'noite', 'noites')}), "
        f"para {contar(pedido.pessoas, 'pessoa', 'pessoas')}. "
        f"Pela tabela do site, o total fica em {formatar_reais(pedido.total)}. "
        f"Código do pedido: {pedido.codigo}. Vim pelo site."
    )
    return f"https://wa.me/{numero}?text={quote(mensagem, safe='')}"
