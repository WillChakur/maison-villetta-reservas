"""Todo o acesso ao PostgreSQL passa por aqui."""

from collections.abc import AsyncIterator, Collection, Mapping, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from psycopg import sql
from psycopg.errors import ExclusionViolation

from reservas.config import Fonte
from reservas.db import Conexao, Pool
from reservas.dominio.chales import Chale
from reservas.dominio.datas import Estadia, Relogio
from reservas.dominio.ical import EventoExterno, EventoProprio
from reservas.dominio.pedidos import (
    PRAZO_DO_SINAL,
    TEMPO_NA_LISTA,
    Estado,
    Ocupacao,
    Origem,
    Pedido,
    gerar_codigo,
)
from reservas.dominio.precos import Cotacao, Descontos, PrecosDoAirbnb

TENTATIVAS_DE_CODIGO = 5

_COLUNAS = sql.SQL(
    "codigo_pedido, origem, chale, lower(estadia), upper(estadia), estado, "
    "pessoas, total_centavos, sinal_centavos, criado_em, expira_em"
)
_RESUMO_NO_CALENDARIO = {Origem.DIRETA: "Reserva direta", Origem.BLOQUEIO: "Bloqueio"}


class DatasOcupadas(Exception):
    pass


class PedidoNaoEncontrado(Exception):
    pass


class PedidoCancelado(Exception):
    pass


@dataclass(frozen=True, slots=True)
class SituacaoDaFonte:
    chale: Chale
    origem: Origem
    sincronizada_em: datetime | None


class Repositorio:
    def __init__(self, pool: Pool, relogio: Relogio, fontes: Collection[Fonte] = ()) -> None:
        self._pool = pool
        self._relogio = relogio
        self._fontes = fontes

    def _origens_externas(self, chale: Chale) -> list[Origem]:
        """Uma fonte que sai da configuração deixa de ocupar datas."""
        return [fonte.origem for fonte in self._fontes if fonte.chale == chale]

    async def periodos_ocupados(
        self, chale: Chale, inicio: date, fim: date
    ) -> list[tuple[date, date]]:
        """Períodos [primeira noite, dia da saída) dentro de [início, fim), já unidos."""
        async with self._pool.connection() as conexao:
            cursor = await conexao.execute(
                """
                SELECT lower(periodo), upper(periodo)
                FROM unnest((
                    SELECT range_agg(estadia * daterange(%(inicio)s, %(fim)s))
                    FROM ocupacoes
                    WHERE chale = %(chale)s
                        AND origem = ANY(%(origens)s::origem_ocupacao[])
                        AND estadia && daterange(%(inicio)s, %(fim)s)
                        AND (
                            estado = 'confirmada'
                            OR (estado = 'aguardando_sinal' AND expira_em > %(agora)s)
                        )
                )) AS periodo
                ORDER BY periodo
                """,
                {
                    "chale": chale,
                    "origens": [
                        Origem.DIRETA,
                        Origem.BLOQUEIO,
                        *self._origens_externas(chale),
                    ],
                    "inicio": inicio,
                    "fim": fim,
                    "agora": self._relogio(),
                },
            )
            return await cursor.fetchall()

    async def ocupacoes(self, desde: date) -> list[Ocupacao]:
        """Reservas confirmadas e bloqueios com alguma noite a partir de `desde`, um por um."""
        async with self._pool.connection() as conexao:
            cursor = await conexao.execute(
                """
                SELECT chale, origem, lower(estadia), upper(estadia)
                FROM ocupacoes
                WHERE estado = 'confirmada' AND upper(estadia) > %(desde)s
                    AND (
                        origem IN ('direta', 'bloqueio')
                        OR (chale, origem) IN (
                            SELECT * FROM unnest(
                                %(chales)s::chale_id[], %(origens)s::origem_ocupacao[]
                            )
                        )
                    )
                ORDER BY estadia, chale, origem
                """,
                {
                    "desde": desde,
                    # Uma fonte que sai da configuração deixa de ocupar datas.
                    "chales": [fonte.chale for fonte in self._fontes],
                    "origens": [fonte.origem for fonte in self._fontes],
                },
            )
            return [
                Ocupacao(Chale(chale), Origem(origem), Estadia(entrada, saida))
                for chale, origem, entrada, saida in await cursor.fetchall()
            ]

    async def criar_pedido(
        self, chale: Chale, estadia: Estadia, pessoas: int, cotacao: Cotacao
    ) -> Pedido:
        return await self._ocupar(
            chale,
            estadia,
            Origem.DIRETA,
            Estado.AGUARDANDO_SINAL,
            pessoas=pessoas,
            total=cotacao.total,
            sinal=cotacao.sinal,
            prazo=PRAZO_DO_SINAL,
        )

    async def anotar_reserva(self, chale: Chale, estadia: Estadia) -> Pedido:
        """Guarda uma venda que a anfitriã fechou por fora. Não há sinal a esperar."""
        return await self._ocupar(chale, estadia, Origem.DIRETA, Estado.CONFIRMADA)

    async def bloquear(self, chale: Chale, estadia: Estadia) -> Pedido:
        """Fecha as datas sem hóspede. A restrição do banco é a mesma das reservas."""
        return await self._ocupar(chale, estadia, Origem.BLOQUEIO, Estado.CONFIRMADA)

    async def _ocupar(
        self,
        chale: Chale,
        estadia: Estadia,
        origem: Origem,
        estado: Estado,
        *,
        pessoas: int | None = None,
        total: int | None = None,
        sinal: int | None = None,
        prazo: timedelta | None = None,
    ) -> Pedido:
        agora = self._relogio()
        async with self._agenda_travada(chale) as conexao:
            await self._recusar_se_ocupada_por_externa(conexao, chale, estadia)
            for _ in range(TENTATIVAS_DE_CODIGO):
                try:
                    cursor = await conexao.execute(
                        sql.SQL(
                            """
                            INSERT INTO ocupacoes (
                                chale, origem, estado, estadia, codigo_pedido, pessoas,
                                total_centavos, sinal_centavos, criado_em, atualizado_em, expira_em
                            ) VALUES (
                                %(chale)s, %(origem)s, %(estado)s,
                                daterange(%(entrada)s, %(saida)s), %(codigo)s, %(pessoas)s,
                                %(total)s, %(sinal)s, %(agora)s, %(agora)s, %(expira_em)s
                            )
                            ON CONFLICT (codigo_pedido) DO NOTHING
                            RETURNING {}
                            """
                        ).format(_COLUNAS),
                        {
                            "chale": chale,
                            "origem": origem,
                            "estado": estado,
                            "entrada": estadia.entrada,
                            "saida": estadia.saida,
                            "codigo": gerar_codigo(),
                            "pessoas": pessoas,
                            "total": total,
                            "sinal": sinal,
                            "agora": agora,
                            "expira_em": agora + prazo if prazo else None,
                        },
                    )
                except ExclusionViolation:
                    raise DatasOcupadas from None
                if linha := await cursor.fetchone():
                    return self._pedido(linha)
        raise RuntimeError("não consegui gerar um código de pedido livre")

    async def listar(self) -> list[Pedido]:
        """O que a anfitriã ainda pode mudar: nem cancelado, nem encerrado, nem abandonado."""
        agora = self._relogio()
        async with self._pool.connection() as conexao:
            cursor = await conexao.execute(
                sql.SQL(
                    """
                    SELECT {} FROM ocupacoes
                    WHERE origem IN ('direta', 'bloqueio') AND estado <> 'cancelada'
                        AND upper(estadia) > %s
                        AND (estado = 'confirmada' OR criado_em > %s)
                    ORDER BY estadia, chale
                    """
                ).format(_COLUNAS),
                [agora.date(), agora - TEMPO_NA_LISTA],
            )
            return [self._pedido(linha) for linha in await cursor.fetchall()]

    async def confirmar(self, codigo: str) -> Pedido:
        """Confirma o pedido. Um pedido expirado volta a valer se as datas continuam livres."""
        chale = (await self._buscar(codigo)).chale
        async with self._agenda_travada(chale) as conexao:
            pedido = await self._ler(conexao, codigo)
            if pedido.estado is Estado.CONFIRMADA:
                return pedido
            if pedido.estado is Estado.CANCELADA:
                raise PedidoCancelado
            await self._recusar_se_ocupada_por_externa(conexao, chale, pedido.estadia)
            return await self._mudar_estado(conexao, codigo, Estado.CONFIRMADA)

    async def cancelar(self, codigo: str) -> Pedido:
        chale = (await self._buscar(codigo)).chale
        async with self._agenda_travada(chale) as conexao:
            pedido = await self._ler(conexao, codigo)
            if pedido.estado is Estado.CANCELADA:
                return pedido
            return await self._mudar_estado(conexao, codigo, Estado.CANCELADA)

    async def reservas_para_exportar(self, chale: Chale) -> list[EventoProprio]:
        async with self._pool.connection() as conexao:
            cursor = await conexao.execute(
                """
                SELECT codigo_pedido, origem, lower(estadia), upper(estadia), atualizado_em
                FROM ocupacoes
                WHERE chale = %s AND origem IN ('direta', 'bloqueio') AND estado = 'confirmada'
                    AND upper(estadia) > %s
                ORDER BY estadia
                """,
                [chale, self._relogio().date()],
            )
            return [
                EventoProprio(
                    codigo,
                    _RESUMO_NO_CALENDARIO[Origem(origem)],
                    Estadia(entrada, saida),
                    atualizado_em,
                )
                for codigo, origem, entrada, saida, atualizado_em in await cursor.fetchall()
            ]

    async def situacao_das_fontes(self) -> list[SituacaoDaFonte]:
        """A última sincronização de cada fonte configurada, ou None se nunca houve uma."""
        async with self._pool.connection() as conexao:
            cursor = await conexao.execute(
                "SELECT chale, origem, ultima_sincronizacao_ok FROM fontes_calendario"
            )
            sincronizadas = {(chale, origem): em for chale, origem, em in await cursor.fetchall()}
        return [
            SituacaoDaFonte(f.chale, f.origem, sincronizadas.get((f.chale, f.origem)))
            for f in self._fontes
        ]

    async def gravar_calendario(self, fonte: Fonte, eventos: Sequence[EventoExterno]) -> None:
        """Deixa as reservas da fonte iguais ao calendário baixado."""
        agora = self._relogio()
        parametros = {
            "chale": fonte.chale,
            "origem": fonte.origem,
            "agora": agora,
            "hoje": agora.date(),
            "uids": [evento.uid for evento in eventos],
            "entradas": [evento.estadia.entrada for evento in eventos],
            "saidas": [evento.estadia.saida for evento in eventos],
        }
        async with self._pool.connection() as conexao, conexao.transaction():
            # Vem primeiro porque trava a linha da fonte: duas sincronizações não se misturam.
            await conexao.execute(
                """
                INSERT INTO fontes_calendario
                    (chale, origem, ultima_tentativa, ultima_sincronizacao_ok, ultimo_erro)
                VALUES (%(chale)s, %(origem)s, %(agora)s, %(agora)s, NULL)
                ON CONFLICT (chale, origem) DO UPDATE SET
                    ultima_tentativa = EXCLUDED.ultima_tentativa,
                    ultima_sincronizacao_ok = EXCLUDED.ultima_sincronizacao_ok,
                    ultimo_erro = NULL
                """,
                parametros,
            )
            await conexao.execute(
                """
                INSERT INTO ocupacoes
                    (chale, origem, estado, estadia, uid_externo, criado_em, atualizado_em)
                SELECT %(chale)s::chale_id, %(origem)s::origem_ocupacao, 'confirmada',
                    daterange(entrada, saida), uid, %(agora)s, %(agora)s
                FROM unnest(%(uids)s::text[], %(entradas)s::date[], %(saidas)s::date[])
                    AS evento (uid, entrada, saida)
                ON CONFLICT (chale, origem, uid_externo) DO UPDATE SET
                    estado = 'confirmada',
                    estadia = EXCLUDED.estadia,
                    atualizado_em = EXCLUDED.atualizado_em
                WHERE ocupacoes.estado <> 'confirmada' OR ocupacoes.estadia <> EXCLUDED.estadia
                """,
                parametros,
            )
            await conexao.execute(
                """
                UPDATE ocupacoes SET estado = 'cancelada', atualizado_em = %(agora)s
                WHERE chale = %(chale)s AND origem = %(origem)s AND estado = 'confirmada'
                    AND upper(estadia) > %(hoje)s
                    AND uid_externo <> ALL(%(uids)s::text[])
                """,
                parametros,
            )

    async def gravar_falha(self, fonte: Fonte, motivo: str) -> None:
        """Registra a tentativa sem tocar nas reservas da última sincronização que funcionou."""
        async with self._pool.connection() as conexao:
            await conexao.execute(
                """
                INSERT INTO fontes_calendario (chale, origem, ultima_tentativa, ultimo_erro)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (chale, origem) DO UPDATE SET
                    ultima_tentativa = EXCLUDED.ultima_tentativa,
                    ultimo_erro = EXCLUDED.ultimo_erro
                """,
                [fonte.chale, fonte.origem, self._relogio(), motivo],
            )

    async def precos_do_airbnb(self, chale: Chale, inicio: date, fim: date) -> PrecosDoAirbnb:
        """As noites de [início, fim) que a anfitriã copiou de lá e os descontos do anúncio."""
        async with self._pool.connection() as conexao:
            cursor = await conexao.execute(
                """
                SELECT noite, centavos FROM precos_das_noites
                WHERE chale = %s AND noite >= %s AND noite < %s
                ORDER BY noite
                """,
                [chale, inicio, fim],
            )
            noites: dict[date, int] = dict(await cursor.fetchall())
        return PrecosDoAirbnb(noites, await self.descontos(chale))

    async def descontos(self, chale: Chale) -> Descontos:
        async with self._pool.connection() as conexao:
            cursor = await conexao.execute(
                "SELECT semana, ultima_hora, dias_da_ultima_hora FROM descontos WHERE chale = %s",
                [chale],
            )
            linha = await cursor.fetchone()
        return Descontos(*linha) if linha else Descontos()

    async def gravar_precos(self, chale: Chale, noites: Mapping[date, int]) -> None:
        """Troca o preço de cada noite. Pode repetir."""
        async with self._pool.connection() as conexao:
            await conexao.execute(
                """
                INSERT INTO precos_das_noites (chale, noite, centavos)
                SELECT %s::chale_id, * FROM unnest(%s::date[], %s::integer[])
                ON CONFLICT (chale, noite) DO UPDATE SET centavos = EXCLUDED.centavos
                """,
                [chale, list(noites), list(noites.values())],
            )

    async def apagar_precos(self, chale: Chale, noites: Estadia) -> None:
        """As noites voltam a seguir a tabela do site. Pode repetir."""
        async with self._pool.connection() as conexao:
            await conexao.execute(
                "DELETE FROM precos_das_noites WHERE chale = %s AND noite >= %s AND noite < %s",
                [chale, noites.entrada, noites.saida],
            )

    async def gravar_descontos(self, chale: Chale, descontos: Descontos) -> None:
        async with self._pool.connection() as conexao:
            await conexao.execute(
                """
                INSERT INTO descontos (chale, semana, ultima_hora, dias_da_ultima_hora)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (chale) DO UPDATE SET
                    semana = EXCLUDED.semana,
                    ultima_hora = EXCLUDED.ultima_hora,
                    dias_da_ultima_hora = EXCLUDED.dias_da_ultima_hora
                """,
                [
                    chale,
                    descontos.semana,
                    descontos.ultima_hora,
                    descontos.dias_da_ultima_hora,
                ],
            )

    @asynccontextmanager
    async def _agenda_travada(self, chale: Chale) -> AsyncIterator[Conexao]:
        """Transação com uma escrita por vez em cada chalé, sem pedidos vencidos no caminho.

        A restrição de exclusão sozinha já impede a sobreposição. Mas inserções simultâneas esperam
        umas pelas outras dentro dela, e o PostgreSQL as derruba por deadlock, uma por segundo.

        Ela também não olha o relógio: um pedido vencido segura as datas até mudar de estado.
        """
        async with self._pool.connection() as conexao, conexao.transaction():
            await conexao.execute(
                "SELECT pg_advisory_xact_lock(hashtext('agenda'), hashtext(%s))", [chale]
            )
            await conexao.execute(
                """
                UPDATE ocupacoes
                SET estado = 'expirada', expira_em = NULL, atualizado_em = %(agora)s
                WHERE chale = %(chale)s AND estado = 'aguardando_sinal' AND expira_em <= %(agora)s
                """,
                {"chale": chale, "agora": self._relogio()},
            )
            yield conexao

    async def _recusar_se_ocupada_por_externa(
        self, conexao: Conexao, chale: Chale, estadia: Estadia
    ) -> None:
        cursor = await conexao.execute(
            """
            SELECT 1 FROM ocupacoes
            WHERE chale = %s AND origem = ANY(%s::origem_ocupacao[])
                AND estado = 'confirmada' AND estadia && daterange(%s, %s)
            LIMIT 1
            """,
            [chale, self._origens_externas(chale), estadia.entrada, estadia.saida],
        )
        if await cursor.fetchone():
            raise DatasOcupadas

    async def _buscar(self, codigo: str) -> Pedido:
        async with self._pool.connection() as conexao:
            return await self._ler(conexao, codigo)

    async def _ler(self, conexao: Conexao, codigo: str) -> Pedido:
        cursor = await conexao.execute(
            sql.SQL("SELECT {} FROM ocupacoes WHERE codigo_pedido = %s").format(_COLUNAS), [codigo]
        )
        linha = await cursor.fetchone()
        if linha is None:
            raise PedidoNaoEncontrado
        return self._pedido(linha)

    async def _mudar_estado(self, conexao: Conexao, codigo: str, estado: Estado) -> Pedido:
        try:
            await conexao.execute(
                """
                UPDATE ocupacoes SET estado = %s, expira_em = NULL, atualizado_em = %s
                WHERE codigo_pedido = %s
                """,
                [estado, self._relogio(), codigo],
            )
        except ExclusionViolation:
            raise DatasOcupadas from None
        return await self._ler(conexao, codigo)

    def _pedido(self, linha: tuple[Any, ...]) -> Pedido:
        (
            codigo,
            origem,
            chale,
            entrada,
            saida,
            estado,
            pessoas,
            total,
            sinal,
            criado_em,
            expira_em,
        ) = linha
        # O banco só marca um pedido como expirado na próxima escrita no chalé.
        venceu = expira_em is not None and expira_em <= self._relogio()
        return Pedido(
            codigo=codigo,
            origem=Origem(origem),
            chale=Chale(chale),
            estadia=Estadia(entrada, saida),
            estado=Estado.EXPIRADA if venceu else Estado(estado),
            pessoas=pessoas,
            total=total,
            sinal=sinal,
            criado_em=criado_em,
            expira_em=None if venceu else expira_em,
        )
