import asyncio
import hmac
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response
from fastapi.security import APIKeyCookie, HTTPAuthorizationCredentials, HTTPBearer
from psycopg import OperationalError

from reservas.api.esquemas import (
    AgendaDesligada,
    AgendaLigada,
    CalendarioDePrecos,
    CotacaoDaEstadia,
    DescontoDaCotacao,
    DescontosDoAnuncio,
    Dia,
    Erro,
    LinhaDaCotacao,
    NoiteNoCalendario,
    NoitesDoChale,
    NovaSessao,
    NovoPedido,
    OcupacaoDoChale,
    OcupacoesPorOrigem,
    PedidoCriado,
    PedidoDaAnfitria,
    PrecoDasNoites,
    PrecosDoChale,
    Saude,
    SaudeDaFonte,
)
from reservas.config import Config
from reservas.dominio.chales import Chale
from reservas.dominio.datas import DIAS_DE_AGENDA, Estadia, Relogio
from reservas.dominio.ical import gerar_calendario
from reservas.dominio.pedidos import (
    Pedido,
    link_do_whatsapp,
    validar_estadia,
    validar_periodo,
    validar_preco,
)
from reservas.dominio.precos import (
    Cotacao,
    Descontos,
    TabelaDePrecos,
    calcular_estadia,
    copiar_do_airbnb,
)
from reservas.limites import LimitePorVisitante
from reservas.repositorio import Repositorio
from reservas.sessao import DURACAO, abrir_sessao, senha_confere, sessao_vale

ATRASO_TOLERADO = timedelta(hours=1)
ROTAS_DA_ANFITRIA = "/api/v1/admin"
COOKIE = "sessao"


class ErroDaApi(Exception):
    def __init__(
        self, status: int, codigo: str, mensagem: str, cabecalhos: dict[str, str] | None = None
    ) -> None:
        super().__init__(mensagem)
        self.status = status
        self.codigo = codigo
        self.mensagem = mensagem
        self.cabecalhos = cabecalhos


@dataclass(frozen=True, slots=True)
class Servicos:
    config: Config
    repositorio: Repositorio
    tabela: TabelaDePrecos
    limite_de_pedidos: LimitePorVisitante
    limite_de_senhas: LimitePorVisitante
    relogio: Relogio


# As dependências são async mesmo sem await: o FastAPI manda as síncronas para outra thread.
async def _servicos(request: Request) -> Servicos:
    servicos: Servicos = request.app.state.servicos
    return servicos


ServicosDaApi = Annotated[Servicos, Depends(_servicos)]


def _limitar(request: Request, limite: LimitePorVisitante) -> None:
    ip = request.client.host if request.client else ""
    if espera := limite.segundos_de_espera(ip):
        raise ErroDaApi(
            429,
            "muitas_tentativas",
            "Muitas tentativas seguidas. Tente de novo em alguns minutos.",
            {"Retry-After": str(espera)},
        )


async def _limitar_pedidos(request: Request, servicos: ServicosDaApi) -> None:
    _limitar(request, servicos.limite_de_pedidos)


async def _limitar_senhas(request: Request, servicos: ServicosDaApi) -> None:
    _limitar(request, servicos.limite_de_senhas)


async def _exigir_anfitria(
    servicos: ServicosDaApi,
    sessao: Annotated[
        str | None,
        Depends(APIKeyCookie(name=COOKIE, auto_error=False, description="Vem do login.")),
    ],
) -> None:
    if not sessao_vale(sessao or "", servicos.config.resumo_da_senha, servicos.relogio()):
        raise ErroDaApi(401, "sem_sessao", "Entre com a senha para continuar.")


async def _exigir_app(
    servicos: ServicosDaApi,
    credencial: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(HTTPBearer(auto_error=False, description="O APP_TOKEN do servidor.")),
    ],
) -> None:
    recebido = credencial.credentials if credencial else ""
    if not _tokens_iguais(recebido, servicos.config.token_do_app):
        raise ErroDaApi(401, "token_invalido", "Token ausente ou errado.")


def _tokens_iguais(recebido: str, esperado: str) -> bool:
    """Compara em tempo constante. Um token que não foi configurado não abre nada."""
    return bool(esperado) and hmac.compare_digest(recebido.encode(), esperado.encode())


def _erros(*status: int) -> dict[int | str, dict[str, Any]]:
    descricoes = {
        400: "Chalé desconhecido",
        401: "Senha ou token errado, ou sessão ausente ou vencida",
        404: "Não encontrado",
        409: "As datas estão ocupadas ou o pedido foi cancelado",
        422: "Datas ou campos inválidos",
        429: "Muitas tentativas seguidas",
        503: "A agenda ou o banco não respondeu",
    }
    return {codigo: {"model": Erro, "description": descricoes[codigo]} for codigo in status}


publicas = APIRouter()
da_anfitria = APIRouter(
    prefix=ROTAS_DA_ANFITRIA,
    tags=["Anfitriã"],
    dependencies=[Depends(_exigir_anfitria)],
    responses=_erros(401, 503),
)


@publicas.get(
    "/api/v1/disponibilidade",
    tags=["Hóspede"],
    summary="Noites ocupadas dos próximos 12 meses",
    responses=_erros(400, 503),
)
async def disponibilidade(chale: Chale, servicos: ServicosDaApi) -> AgendaLigada | AgendaDesligada:
    """Junta as reservas do Airbnb, do Booking, do Google e as diretas, e devolve só as datas."""
    sincronizacoes = await _exigir_agendas(servicos, chale)
    agora = servicos.relogio()
    hoje = agora.date()
    ocupado = await servicos.repositorio.periodos_ocupados(
        chale, hoje, hoje + timedelta(days=DIAS_DE_AGENDA)
    )
    if not sincronizacoes and not ocupado:
        return AgendaDesligada(chale=chale, agenda=False)
    return AgendaLigada(
        chale=chale, agenda=True, atualizado_em=min(sincronizacoes, default=agora), ocupado=ocupado
    )


@publicas.get(
    "/api/v1/cotacao",
    tags=["Hóspede"],
    summary="Preço e disponibilidade de uma estadia",
    responses=_erros(400, 422, 503),
)
async def cotacao(
    chale: Chale, entrada: Dia, saida: Dia, servicos: ServicosDaApi
) -> CotacaoDaEstadia:
    """Calcula o mesmo valor que a página /reservar/ mostra."""
    estadia = validar_estadia(entrada, saida, servicos.relogio().date(), servicos.tabela)
    await _exigir_agendas(servicos, chale)
    ocupado = await servicos.repositorio.periodos_ocupados(chale, entrada, saida)
    valores = await _calcular(servicos, chale, estadia)
    primeira_noite_ocupada = ocupado[0][0] if ocupado else None
    return _montar_cotacao(servicos.tabela, chale, estadia, valores, primeira_noite_ocupada)


@publicas.post(
    "/api/v1/pedidos",
    tags=["Hóspede"],
    summary="Segura as datas por 30 minutos",
    status_code=201,
    dependencies=[Depends(_limitar_pedidos)],
    responses=_erros(400, 409, 422, 429, 503),
)
async def criar_pedido(novo: NovoPedido, servicos: ServicosDaApi) -> PedidoCriado:
    """Cria a pré-reserva e devolve o link do WhatsApp com o resumo e o código do pedido."""
    estadia = validar_estadia(novo.entrada, novo.saida, servicos.relogio().date(), servicos.tabela)
    await _exigir_agendas(servicos, novo.chale)
    valores = await _calcular(servicos, novo.chale, estadia)
    pedido = await servicos.repositorio.criar_pedido(novo.chale, estadia, novo.pessoas, valores)
    assert pedido.expira_em
    return PedidoCriado(
        codigo=pedido.codigo,
        expira_em=pedido.expira_em,
        cotacao=_montar_cotacao(servicos.tabela, novo.chale, estadia, valores, None),
        whatsapp_base_url=link_do_whatsapp(servicos.config.numero_do_whatsapp, pedido),
    )


@publicas.get(
    "/api/v1/precos",
    tags=["Site"],
    summary="As noites que custam o mesmo que no Airbnb",
    responses=_erros(503),
)
async def precos(servicos: ServicosDaApi) -> dict[Chale, PrecosDoChale]:
    """De hoje em diante. As noites que não estão aqui seguem a tabela que vai na página do site."""
    hoje = servicos.relogio().date()
    fim = hoje + timedelta(days=DIAS_DE_AGENDA)
    publicados = {}
    for chale in Chale:
        do_airbnb = await servicos.repositorio.precos_do_airbnb(chale, hoje, fim)
        publicados[chale] = PrecosDoChale(
            noites=dict(do_airbnb.noites),
            descontos=DescontosDoAnuncio.model_validate(do_airbnb.descontos),
        )
    return publicados


@publicas.post(
    f"{ROTAS_DA_ANFITRIA}/sessao",
    tags=["Anfitriã"],
    summary="Entra com a senha",
    status_code=204,
    dependencies=[Depends(_limitar_senhas)],
    responses=_erros(401, 422, 429),
)
async def entrar(nova: NovaSessao, resposta: Response, servicos: ServicosDaApi) -> None:
    """Devolve um cookie que vale por 12 horas e que o JavaScript da página não consegue ler."""
    resumo = servicos.config.resumo_da_senha
    # O scrypt é lento de propósito. Em outra thread, ele não segura as outras visitas.
    if not await asyncio.to_thread(senha_confere, nova.senha, resumo):
        raise ErroDaApi(401, "senha_errada", "Senha errada.")
    resposta.set_cookie(
        COOKIE,
        abrir_sessao(resumo, servicos.relogio()),
        max_age=int(DURACAO.total_seconds()),
        path=ROTAS_DA_ANFITRIA,
        secure=True,
        httponly=True,
        samesite="strict",
    )


@publicas.delete(
    f"{ROTAS_DA_ANFITRIA}/sessao", tags=["Anfitriã"], summary="Encerra a sessão", status_code=204
)
async def sair(resposta: Response) -> None:
    """Apaga o cookie do navegador. Pode repetir sem efeito."""
    resposta.delete_cookie(
        COOKIE, path=ROTAS_DA_ANFITRIA, secure=True, httponly=True, samesite="strict"
    )


@da_anfitria.get("/pedidos", summary="Pedidos, reservas diretas e bloqueios que ainda valem")
async def listar_pedidos(servicos: ServicosDaApi) -> list[PedidoDaAnfitria]:
    """Ficam de fora os cancelados e as estadias que já terminaram.

    Um pedido que passou dos 30 minutos aparece como expirado e ainda pode ser confirmado. Sem
    confirmação, ele sai da lista em uma semana.
    """
    return [_montar_pedido(pedido) for pedido in await servicos.repositorio.listar()]


@da_anfitria.post(
    "/reservas",
    summary="Anota uma reserva que a anfitriã já fechou",
    status_code=201,
    responses=_erros(400, 409, 422),
)
async def anotar_reserva(noites: NoitesDoChale, servicos: ServicosDaApi) -> PedidoDaAnfitria:
    """Para a venda feita por fora, como no WhatsApp. Já nasce confirmada, sem pessoas nem preço."""
    periodo = validar_periodo(noites.entrada, noites.saida, servicos.relogio().date())
    return _montar_pedido(await servicos.repositorio.anotar_reserva(noites.chale, periodo))


@da_anfitria.post(
    "/bloqueios",
    summary="Fecha datas sem hóspede",
    status_code=201,
    responses=_erros(400, 409, 422),
)
async def bloquear(noites: NoitesDoChale, servicos: ServicosDaApi) -> PedidoDaAnfitria:
    """Não exige estadia mínima. Para liberar as datas, cancele o bloqueio pelo código."""
    periodo = validar_periodo(noites.entrada, noites.saida, servicos.relogio().date())
    return _montar_pedido(await servicos.repositorio.bloquear(noites.chale, periodo))


@da_anfitria.post(
    "/pedidos/{codigo}/confirmar",
    summary="Confirma o pedido depois do sinal",
    responses=_erros(404, 409),
)
async def confirmar(codigo: str, servicos: ServicosDaApi) -> PedidoDaAnfitria:
    """Pode repetir sem efeito. Um pedido expirado volta a valer se as datas continuam livres."""
    return _montar_pedido(await servicos.repositorio.confirmar(codigo))


@da_anfitria.post(
    "/pedidos/{codigo}/cancelar",
    summary="Cancela o pedido ou o bloqueio e libera as datas",
    responses=_erros(404),
)
async def cancelar(codigo: str, servicos: ServicosDaApi) -> PedidoDaAnfitria:
    """Pode repetir sem efeito. Um pedido cancelado não volta."""
    return _montar_pedido(await servicos.repositorio.cancelar(codigo))


@da_anfitria.get(
    "/precos/{chale}", summary="O calendário de preços do chalé", responses=_erros(400)
)
async def calendario_de_precos(chale: Chale, servicos: ServicosDaApi) -> CalendarioDePrecos:
    """Mostra cada noite como o calendário do Airbnb, para comparar os dois."""
    hoje = servicos.relogio().date()
    agenda = Estadia(hoje, hoje + timedelta(days=DIAS_DE_AGENDA))
    do_airbnb = await servicos.repositorio.precos_do_airbnb(chale, agenda.entrada, agenda.saida)

    def preco(noite: date) -> NoiteNoCalendario:
        copiado = do_airbnb.de_hoje(noite, hoje)
        if copiado is not None:
            return NoiteNoCalendario(preco=copiado, da_tabela=False)
        _, da_tabela = servicos.tabela.diaria_de(chale, noite)
        return NoiteNoCalendario(preco=da_tabela, da_tabela=True)

    return CalendarioDePrecos(
        noites={noite: preco(noite) for noite in agenda},
        descontos=DescontosDoAnuncio.model_validate(do_airbnb.descontos),
    )


@da_anfitria.put(
    "/precos/{chale}/noites",
    summary="Copia para o site o preço que o Airbnb mostra",
    responses=_erros(400, 422),
)
async def mudar_precos(
    chale: Chale, novo: PrecoDasNoites, servicos: ServicosDaApi
) -> CalendarioDePrecos:
    """Pode repetir sem efeito."""
    hoje = servicos.relogio().date()
    noites = validar_periodo(novo.entrada, novo.saida, hoje)
    for preco in (novo.preco, novo.no_fim_de_semana):
        if preco is not None:
            validar_preco(preco)
    descontos = await servicos.repositorio.descontos(chale)
    await servicos.repositorio.gravar_precos(
        chale, copiar_do_airbnb(noites, novo.preco, novo.no_fim_de_semana, descontos, hoje)
    )
    return await calendario_de_precos(chale, servicos)


@da_anfitria.delete(
    "/precos/{chale}/noites",
    summary="Devolve as noites à tabela do site",
    responses=_erros(400, 422),
)
async def voltar_a_tabela(
    chale: Chale, entrada: Dia, saida: Dia, servicos: ServicosDaApi
) -> CalendarioDePrecos:
    """Pode repetir sem efeito."""
    noites = validar_periodo(entrada, saida, servicos.relogio().date())
    await servicos.repositorio.apagar_precos(chale, noites)
    return await calendario_de_precos(chale, servicos)


@da_anfitria.put(
    "/precos/{chale}/descontos",
    summary="Copia os descontos do anúncio",
    responses=_erros(400, 422),
)
async def mudar_descontos(
    chale: Chale, novos: DescontosDoAnuncio, servicos: ServicosDaApi
) -> CalendarioDePrecos:
    """O preço cheio de cada noite continua o mesmo, como no Airbnb."""
    descontos = Descontos(novos.semana, novos.ultima_hora, novos.dias_da_ultima_hora)
    await servicos.repositorio.gravar_descontos(chale, descontos)
    return await calendario_de_precos(chale, servicos)


@publicas.get(
    "/api/v1/ocupacoes",
    tags=["App da pousada"],
    summary="Por qual canal cada chalé foi ocupado",
    dependencies=[Depends(_exigir_app)],
    responses=_erros(401, 422, 503),
)
async def ocupacoes(desde: Dia, servicos: ServicosDaApi) -> OcupacoesPorOrigem:
    """Reservas confirmadas e bloqueios com alguma noite a partir de `desde`.

    Se uma agenda para de responder, as reservas dela continuam na lista e `emDia` fica falso.
    """
    return OcupacoesPorOrigem(
        fontes=await _saude_das_fontes(servicos),
        ocupacoes=[
            OcupacaoDoChale(
                chale=ocupacao.chale,
                origem=ocupacao.origem,
                entrada=ocupacao.estadia.entrada,
                saida=ocupacao.estadia.saida,
            )
            for ocupacao in await servicos.repositorio.ocupacoes(desde)
        ],
    )


@publicas.get(
    "/calendarios/{chale}/{token}.ics",
    tags=["Airbnb"],
    summary="Reservas diretas confirmadas e bloqueios, em iCal",
    response_class=Response,
    responses={200: {"content": {"text/calendar": {}}}, **_erros(404, 503)},
)
async def calendario(chale: str, token: str, servicos: ServicosDaApi) -> Response:
    """O Airbnb importa este link para fechar as mesmas datas."""
    if not _tokens_iguais(token, servicos.config.tokens_ics.get(chale, "")):
        raise ErroDaApi(404, "nao_encontrado", "Calendário não encontrado.")
    reservas = await servicos.repositorio.reservas_para_exportar(Chale(chale))
    return Response(gerar_calendario(reservas), media_type="text/calendar; charset=utf-8")


@publicas.get(
    "/healthz",
    tags=["Operação"],
    summary="Situação do banco e das agendas",
    responses={503: {"model": Saude, "description": "Banco fora do ar ou agenda atrasada"}},
)
async def saude(resposta: Response, servicos: ServicosDaApi) -> Saude:
    try:
        fontes = await _saude_das_fontes(servicos)
    except OperationalError:
        resposta.status_code = 503
        return Saude(banco="fora do ar", fontes=[])
    if not all(fonte.em_dia for fonte in fontes):
        resposta.status_code = 503
    return Saude(banco="ok", fontes=fontes)


async def _saude_das_fontes(servicos: Servicos) -> list[SaudeDaFonte]:
    situacoes = await servicos.repositorio.situacao_das_fontes()
    agora = servicos.relogio()
    fontes = []
    for situacao in situacoes:
        atraso = agora - situacao.sincronizada_em if situacao.sincronizada_em else None
        fontes.append(
            SaudeDaFonte(
                chale=situacao.chale,
                origem=situacao.origem,
                em_dia=atraso is not None and atraso <= ATRASO_TOLERADO,
                segundos_desde_a_ultima=None if atraso is None else int(atraso.total_seconds()),
            )
        )
    return fontes


async def _exigir_agendas(servicos: Servicos, chale: Chale) -> list[datetime]:
    """Quando cada agenda do chalé respondeu pela última vez.

    Se uma delas nunca respondeu, a API não tem como dizer que uma noite está livre.
    """
    fontes = [f for f in await servicos.repositorio.situacao_das_fontes() if f.chale == chale]
    momentos = [fonte.sincronizada_em for fonte in fontes if fonte.sincronizada_em]
    if len(momentos) < len(fontes):
        raise ErroDaApi(503, "agenda_indisponivel", "A agenda não respondeu.")
    return momentos


async def _calcular(servicos: Servicos, chale: Chale, estadia: Estadia) -> Cotacao:
    do_airbnb = await servicos.repositorio.precos_do_airbnb(chale, estadia.entrada, estadia.saida)
    hoje = servicos.relogio().date()
    return calcular_estadia(servicos.tabela, do_airbnb, chale, estadia, hoje)


def _montar_cotacao(
    tabela: TabelaDePrecos,
    chale: Chale,
    estadia: Estadia,
    valores: Cotacao,
    primeira_noite_ocupada: date | None,
) -> CotacaoDaEstadia:
    return CotacaoDaEstadia(
        chale=chale,
        entrada=estadia.entrada,
        saida=estadia.saida,
        noites=len(estadia),
        minimo_noites=tabela.minimo_de_noites(estadia.entrada),
        disponivel=primeira_noite_ocupada is None,
        primeira_noite_ocupada=primeira_noite_ocupada,
        linhas=[
            LinhaDaCotacao(
                rotulo=linha.rotulo,
                noites=linha.noites,
                diaria=linha.diaria,
                subtotal=linha.subtotal,
            )
            for linha in valores.linhas
        ],
        desconto=(
            DescontoDaCotacao(
                nome=valores.desconto.nome,
                rotulo=valores.desconto.rotulo,
                valor=valores.desconto.valor,
            )
            if valores.desconto
            else None
        ),
        limpeza=valores.limpeza,
        total=valores.total,
        sinal=valores.sinal,
    )


def _montar_pedido(pedido: Pedido) -> PedidoDaAnfitria:
    return PedidoDaAnfitria(
        codigo=pedido.codigo,
        origem=pedido.origem,
        estado=pedido.estado,
        chale=pedido.chale,
        entrada=pedido.estadia.entrada,
        saida=pedido.estadia.saida,
        pessoas=pedido.pessoas,
        total=pedido.total,
        sinal=pedido.sinal,
        criado_em=pedido.criado_em,
        expira_em=pedido.expira_em,
    )
