-- Os preços copiados do calendário do Airbnb, noite por noite, e os descontos do anúncio. Uma noite
-- sem linha aqui segue a tabela de dados/precos.json. Como o 001, este arquivo pode rodar quantas
-- vezes for preciso.

CREATE TABLE IF NOT EXISTS precos_das_noites (
    chale chale_id NOT NULL,
    noite date NOT NULL,
    -- O preço cheio. O calendário do Airbnb já mostra as noites próximas com o desconto.
    centavos integer NOT NULL CHECK (centavos > 0),
    PRIMARY KEY (chale, noite)
);

-- Em porcento. Zero é sem desconto.
CREATE TABLE IF NOT EXISTS descontos (
    chale chale_id PRIMARY KEY,
    semana smallint NOT NULL CHECK (semana BETWEEN 0 AND 99),
    ultima_hora smallint NOT NULL CHECK (ultima_hora BETWEEN 0 AND 99),
    dias_da_ultima_hora smallint NOT NULL CHECK (dias_da_ultima_hora > 0)
);
