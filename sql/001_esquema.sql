-- Pode rodar quantas vezes for preciso: a API aplica este arquivo toda vez que inicia.

CREATE EXTENSION IF NOT EXISTS btree_gist;

DO $$
BEGIN
    CREATE TYPE chale_id AS ENUM ('maison', 'villetta', 'piemont');
EXCEPTION WHEN duplicate_object THEN NULL;
END
$$;

DO $$
BEGIN
    CREATE TYPE origem_ocupacao AS ENUM ('airbnb', 'google', 'direta', 'bloqueio');
EXCEPTION WHEN duplicate_object THEN NULL;
END
$$;

DO $$
BEGIN
    CREATE TYPE estado_ocupacao AS ENUM ('aguardando_sinal', 'confirmada', 'cancelada', 'expirada');
EXCEPTION WHEN duplicate_object THEN NULL;
END
$$;

CREATE TABLE IF NOT EXISTS ocupacoes (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    chale chale_id NOT NULL,
    origem origem_ocupacao NOT NULL,
    estado estado_ocupacao NOT NULL,
    estadia daterange NOT NULL,
    uid_externo text,
    codigo_pedido text UNIQUE,
    pessoas smallint,
    total_centavos integer,
    sinal_centavos integer,
    criado_em timestamptz NOT NULL,
    atualizado_em timestamptz NOT NULL,
    expira_em timestamptz,

    CONSTRAINT estadia_valida CHECK (
        NOT isempty(estadia) AND NOT lower_inf(estadia) AND NOT upper_inf(estadia)
    ),

    -- Um CHECK que resulta em NULL é aceito, por isso cada campo obrigatório tem IS NOT NULL.
    CONSTRAINT origem_consistente CHECK (
        CASE origem
            WHEN 'direta' THEN
                uid_externo IS NULL
                AND codigo_pedido IS NOT NULL
                AND pessoas IS NOT NULL AND pessoas BETWEEN 1 AND 2
                AND total_centavos IS NOT NULL AND total_centavos > 0
            WHEN 'bloqueio' THEN
                uid_externo IS NULL
                AND codigo_pedido IS NOT NULL
                AND pessoas IS NULL
                AND total_centavos IS NULL
                AND sinal_centavos IS NULL
                AND estado IN ('confirmada', 'cancelada')
            ELSE
                uid_externo IS NOT NULL
                AND codigo_pedido IS NULL
                AND pessoas IS NULL
                AND total_centavos IS NULL
                AND sinal_centavos IS NULL
                AND estado IN ('confirmada', 'cancelada')
        END
    ),

    CONSTRAINT expiracao_consistente CHECK (
        (estado = 'aguardando_sinal') = (expira_em IS NOT NULL)
    ),

    CONSTRAINT externo_unico UNIQUE (chale, origem, uid_externo),

    -- Só o que nasce aqui: reservas diretas e bloqueios. As externas já aconteceram no Airbnb ou no
    -- Google e precisam entrar mesmo quando se sobrepõem: a mesma estadia pode estar nas duas agendas.
    CONSTRAINT diretas_sem_sobreposicao EXCLUDE USING gist (
        chale WITH =,
        estadia WITH &&
    ) WHERE (origem IN ('direta', 'bloqueio') AND estado IN ('aguardando_sinal', 'confirmada'))
);

CREATE TABLE IF NOT EXISTS fontes_calendario (
    chale chale_id NOT NULL,
    origem origem_ocupacao NOT NULL CHECK (origem IN ('airbnb', 'google')),
    ultima_tentativa timestamptz NOT NULL,
    ultima_sincronizacao_ok timestamptz,
    ultimo_erro text,
    PRIMARY KEY (chale, origem)
);
