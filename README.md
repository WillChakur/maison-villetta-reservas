# Maison & Villetta Reservas

[![CI](../../actions/workflows/ci.yml/badge.svg)](../../actions/workflows/ci.yml)

Sistema de reservas diretas para três chalés. O hóspede vê as datas livres e o preço, e o pedido dele segura as noites por 30 minutos. A anfitriã confirma o pedido, anota a venda que fechou por fora, bloqueia datas e acerta os preços em um painel, pelo celular. Uma API em Python com PostgreSQL mantém tudo em sincronia com o Airbnb, o Booking e o Google Agenda.

[Abra a demonstração](https://reservas.nuvistudio.com.br), faça um pedido como hóspede e confirme no [painel da anfitriã](https://reservas.nuvistudio.com.br/painel/), que mostra a senha na própria tela. Os dados são inventados e recomeçam às 4h.

<img src="docs/imagens/hospede.png" alt="Tela do hóspede no celular, com o calendário e o preço" width="300"> <img src="docs/imagens/painel.png" alt="Painel da anfitriã no celular, com um pedido no prazo e outro vencido" width="300">

## O problema

O site da [Maison & Villetta](https://maisonvilleta.com.br) mostra as datas livres de três chalés e leva o hóspede ao WhatsApp da anfitriã. As reservas estão em duas agendas, a do Airbnb e uma do Google com as reservas diretas. Um script PHP lê as duas e devolve as noites ocupadas, sem registrar nada no servidor. Isso deixa dois buracos:

- Duas pessoas podem pedir as mesmas noites, porque o pedido não segura as datas.
- O preço só existe no navegador, e o servidor não sabe o que o hóspede viu.

Este sistema guarda as reservas no PostgreSQL, calcula o preço no servidor e segura as datas por 30 minutos depois do pedido. Ele também exporta as reservas diretas e os bloqueios em um calendário que o Airbnb importa. Uma consulta protegida diz ao app da pousada por qual canal cada chalé foi ocupado.

## Como funciona

```mermaid
flowchart LR
    hospede[Tela do hóspede] -- consulta, cota e pede --> api[API em FastAPI]
    anfitria[Painel da anfitriã] -- confirma, anota, cancela, bloqueia e põe preço --> api
    app[App da pousada] -- lê o canal de cada reserva --> api
    agendas[Airbnb, Booking e Google Agenda] -- iCal a cada 15 min --> api
    api <--> banco[(PostgreSQL 18)]
    api -- iCal das reservas diretas --> airbnb[Airbnb]
```

1. O hóspede escolhe as datas. A API calcula o preço e diz se as noites estão livres.
2. O pedido segura as datas por 30 minutos e devolve um link do WhatsApp com um código, como `MV-7K2Q`.
3. A anfitriã recebe o sinal e confirma o pedido no painel. Sem confirmação, as datas voltam a ficar livres.
4. O Airbnb importa o calendário da API e bloqueia as noites confirmadas.

Quando a anfitriã fecha uma venda por fora, como no WhatsApp, ela anota a reserva no painel. A reserva já entra confirmada e fecha as noites nos mesmos lugares.

O preço de uma noite aberta no Airbnb também entra pelo painel. Uma pessoa copia o que o calendário de lá mostra, e o site passa a cobrar o mesmo, com os mesmos descontos. As outras noites seguem a tabela da família.

## Resultados medidos

| O que foi testado | Resultado |
| --- | --- |
| 50 pedidos simultâneos pelas mesmas noites | 1 aceito e 49 recusados em todas as 10 disputas, em até 409 ms |
| Noites ocupadas, comparadas com o PHP que está em produção | Nenhuma diferença em 900 agendas sorteadas |
| Preços, comparados com o JavaScript do site | Nenhuma diferença em 9.966 cotações |
| Sincronizar 3 agendas com 200 reservas cada | 61 ms, sem contar a rede |
| JavaScript que a tela do hóspede baixa, comprimido | 80 kB |
| Consultar a disponibilidade, uma visita por vez | 3,0 ms na mediana |
| Consultar a disponibilidade, 30 conexões sem pausa | 550 respostas por segundo, nenhum erro |

[As medições](docs/medicoes.md) trazem a máquina, os comandos para repetir e as metas que não foram atingidas.

## Rodar no seu computador

Você só precisa do Docker.

```sh
docker compose up -d --build --wait
```

- A tela do hóspede fica em <http://localhost:8080>.
- O painel da anfitriã fica em <http://localhost:8080/painel/>. A senha local é `senha-local-da-anfitria`.
- A documentação da API fica em <http://localhost:8000/docs>.

O ambiente local usa agendas inventadas e não precisa de `.env`. Se uma porta estiver ocupada, defina `PORTA_DAS_TELAS`, `PORTA_DA_API` ou `PORTA_DO_BANCO` com outro número.

Para ver a demonstração, com seis pedidos prontos e a senha do painel na própria tela, suba a outra instalação. Ela abre em <http://localhost>:

```sh
docker compose -f infra/compose.demo.yml up -d --build --wait
```

Para percorrer uma reserva inteira, da cotação ao cancelamento:

```sh
docker compose run --rm testes python scripts/roteiro.py http://api:8000
```

Para rodar as mesmas verificações do CI:

```sh
docker compose run --rm testes ruff check .
docker compose run --rm testes ruff format --check .
docker compose run --rm testes mypy
docker compose run --rm testes
docker compose run --rm testes-das-telas npm run verificar
docker compose run --rm testes-das-telas
docker compose -f infra/compose.demo.yml run --rm testes-das-telas
```

Os dois últimos comandos abrem as telas em um Chromium e fazem pedidos de verdade, um no ambiente local e outro na demonstração. A API aceita 10 pedidos e 5 senhas por visitante a cada 15 minutos. Para repetir antes disso, zere a contagem com `docker compose restart api`.

Para encerrar e apagar os dois bancos, o que também resolve um erro de esquema depois de atualizar o projeto:

```sh
docker compose down -v
docker compose -f infra/compose.demo.yml down -v
```

## Rotas

| Rota | Quem usa | O que faz |
| --- | --- | --- |
| `GET /api/v1/disponibilidade` | Site | Lista as noites ocupadas dos próximos 12 meses |
| `GET /api/v1/cotacao` | Site | Calcula o total e o sinal, e diz se as datas estão livres |
| `POST /api/v1/pedidos` | Site | Segura as datas e devolve o link do WhatsApp |
| `GET /api/v1/precos` | Site | Lista o preço de cada noite copiada do Airbnb e os descontos de cada chalé |
| `POST /api/v1/admin/sessao` | Anfitriã | Entra com a senha e recebe um cookie que vale 12 horas |
| `DELETE /api/v1/admin/sessao` | Anfitriã | Encerra a sessão |
| `GET /api/v1/admin/pedidos` | Anfitriã | Lista os pedidos, as reservas diretas e os bloqueios que ainda valem |
| `POST /api/v1/admin/pedidos/{codigo}/confirmar` | Anfitriã | Confirma o pedido depois do sinal |
| `POST /api/v1/admin/pedidos/{codigo}/cancelar` | Anfitriã | Cancela o pedido, a reserva ou o bloqueio e libera as datas |
| `POST /api/v1/admin/reservas` | Anfitriã | Anota uma reserva que ela já fechou por fora |
| `POST /api/v1/admin/bloqueios` | Anfitriã | Fecha datas sem hóspede |
| `GET /api/v1/admin/precos/{chale}` | Anfitriã | Mostra quanto o site cobra em cada noite dos próximos 12 meses |
| `PUT /api/v1/admin/precos/{chale}/noites` | Anfitriã | Guarda o preço que o Airbnb mostra em uma ou mais noites |
| `DELETE /api/v1/admin/precos/{chale}/noites` | Anfitriã | Devolve as noites ao preço da tabela |
| `PUT /api/v1/admin/precos/{chale}/descontos` | Anfitriã | Guarda os descontos do anúncio |
| `GET /api/v1/ocupacoes` | App da pousada | Lista as reservas confirmadas e os bloqueios, com o canal de cada um |
| `GET /calendarios/{chale}/{token}.ics` | Airbnb | Exporta as reservas diretas confirmadas e os bloqueios |
| `GET /healthz` | Monitoramento | Mostra a situação do banco e de cada agenda |

## Decisões principais

- **Duas reservas diretas nunca dividem uma noite, e um bloqueio também não.** Quem garante é uma restrição de exclusão do PostgreSQL, não uma conferência no código. Uma trava por chalé evita os deadlocks que ela causa sob disputa.
- **As reservas externas podem se sobrepor.** Elas já aconteceram fora daqui. Recusar uma delas só esconderia o conflito.
- **O preço é igual ao do site, até no arredondamento.** Um teste executa o JavaScript publicado e compara centavo por centavo.
- **O preço do Airbnb entra à mão.** Os termos de lá proíbem programas que leem o site, então nenhum programa daqui abre um anúncio.
- **Uma falha na agenda nunca libera datas.** A API mantém a última versão boa e avisa em `/healthz`.
- **Os tipos das telas saem da API.** Se um campo mudar no Python, a compilação das telas falha.
- **A sessão da anfitriã fica em um cookie que o JavaScript não lê.** O servidor guarda só o resultado do `scrypt` da senha.
- **Repetir uma confirmação é seguro.** Dois toques, uma conexão que caiu ou um segundo aparelho chegam ao mesmo resultado.
- **A demonstração é outra instalação.** Ela tem banco e senha próprios, não lê o `.env` da pousada e recomeça toda madrugada.
- **Nenhum dado pessoal entra no banco.** Nomes e telefones ficam no WhatsApp e nas agendas de origem.

[O registro de decisões](docs/decisoes.md) explica cada uma, com o experimento que a sustenta e o que ficou de fora.

## Estrutura

```text
src/reservas/
  dominio/          regras puras: datas, preços, pedidos e iCal
  api/              rotas e formato das respostas
  repositorio.py    todo o acesso ao PostgreSQL
  sincronizacao.py  busca as agendas externas
  main.py           monta a aplicação
telas/
  src/              tela do hóspede e painel, em React e TypeScript
  testes/           testes em um navegador de verdade
sql/                esquema do banco
dados/precos.json   tabela de preços copiada do site
scripts/            roteiro, medições, comparações com o site e dados de exemplo
tests/              testes contra um PostgreSQL de verdade
infra/              Caddy e Compose da pousada e da demonstração
docs/               decisões, medições e publicação
```

## Situação do projeto

A pousada usa o sistema desde 24/12/2026, em um servidor só dela. A API lê o Airbnb dos três chalés, e o Airbnb e o site leem o calendário que ela exporta. No mesmo dia, uma noite de teste bloqueada no painel em cada chalé fechou nos dois, sem trocar nenhum. O app da pousada consulta por qual canal cada chalé foi ocupado.

Ainda faltam duas ligações:

- **Booking:** o sistema já lê o calendário dele, mas a pousada ainda não o ligou.
- **Pedido pelo site:** a página de reservas continua com o PHP e leva o hóspede ao WhatsApp sem segurar as datas.

A demonstração roda a mesma versão em outro servidor. Os dois ficam na AWS, em São Paulo. [O guia de publicação](docs/publicacao.md) descreve os passos.

## Uso de IA

O Claude Code, da Anthropic, escreveu o código, os testes e a documentação deste repositório em dezembro de 2026, a partir da especificação do projeto de William Chakur. Uma versão escrita à mão está no começo, em outro repositório.
