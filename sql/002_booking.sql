-- O Booking passa a ser uma agenda externa. Como o 001, pode rodar quantas vezes for preciso.

-- O PostgreSQL só deixa usar um valor novo depois desta transação. Por isso a restrição cita as
-- origens que nascem aqui, e não as que vêm de fora.
ALTER TYPE origem_ocupacao ADD VALUE IF NOT EXISTS 'booking';

ALTER TABLE fontes_calendario
    DROP CONSTRAINT IF EXISTS fontes_calendario_origem_check,
    ADD CONSTRAINT fontes_calendario_origem_check CHECK (origem NOT IN ('direta', 'bloqueio'));
