from psycopg import AsyncConnection, OperationalError
from psycopg.rows import TupleRow
from psycopg_pool import AsyncConnectionPool

from reservas.config import PASTA_SQL

type Conexao = AsyncConnection[TupleRow]
type Pool = AsyncConnectionPool[AsyncConnection[TupleRow]]


def criar_pool(url: str) -> Pool:
    async def conferir(conexao: Conexao) -> None:
        try:
            await pool.check_connection(conexao)
        except OperationalError:
            # O banco reiniciou e as outras conexões morreram junto. Sem trocar todas de uma vez, o
            # pool testa uma por uma, espera cada vez mais entre elas e estoura o prazo da visita.
            await pool.drain()
            raise

    pool: Pool = AsyncConnectionPool(
        url,
        open=False,
        min_size=2,
        max_size=10,
        timeout=3,
        check=conferir,
        kwargs={
            # Leituras gastam uma ida ao banco em vez de três. Escritas abrem transação explícita.
            "autocommit": True,
            "connect_timeout": 3,
            "options": "-c timezone=America/Sao_Paulo",
        },
    )
    return pool


async def aplicar_esquema(pool: Pool) -> None:
    async with pool.connection() as conexao, conexao.transaction():
        # Duas instâncias que iniciam juntas não podem criar os mesmos tipos ao mesmo tempo.
        await conexao.execute("SELECT pg_advisory_xact_lock(hashtext('esquema'))")
        for arquivo in sorted(PASTA_SQL.glob("*.sql")):
            await conexao.execute(arquivo.read_bytes())
