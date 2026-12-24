-- A anfitriã passa a anotar a venda que fechou por fora, como no WhatsApp. Ela já nasce confirmada,
-- sem pessoas nem preço. O pedido do hóspede continua precisando dos dois. Como o 001, este arquivo
-- pode rodar quantas vezes for preciso.
ALTER TABLE ocupacoes
    DROP CONSTRAINT IF EXISTS origem_consistente,
    ADD CONSTRAINT origem_consistente CHECK (
        CASE
            WHEN origem = 'direta' AND num_nonnulls(pessoas, total_centavos, sinal_centavos) > 0 THEN
                uid_externo IS NULL
                AND codigo_pedido IS NOT NULL
                AND pessoas IS NOT NULL AND pessoas BETWEEN 1 AND 2
                AND total_centavos IS NOT NULL AND total_centavos > 0
            WHEN origem IN ('direta', 'bloqueio') THEN
                uid_externo IS NULL
                AND codigo_pedido IS NOT NULL
                AND num_nonnulls(pessoas, total_centavos, sinal_centavos) = 0
                AND estado IN ('confirmada', 'cancelada')
            ELSE
                uid_externo IS NOT NULL
                AND codigo_pedido IS NULL
                AND num_nonnulls(pessoas, total_centavos, sinal_centavos) = 0
                AND estado IN ('confirmada', 'cancelada')
        END
    );
