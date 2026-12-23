# Medições

Medidas de 22 de dezembro de 2026, em um notebook com Intel Core i7-7700HQ (4 núcleos, 8 threads) e Docker Desktop 29.10 no Windows 10. A API, o PostgreSQL 18 e o gerador de carga rodaram na mesma máquina, então os tempos não incluem rede.

Para repetir, feche os outros programas e rode:

```sh
docker compose build testes
docker compose run --rm testes python scripts/medir.py
```

O script inicia uma API própria, com as opções do `Dockerfile`, um banco novo e 200 reservas por chalé. As reservas ocupam uma noite sim, outra não. É a agenda mais pesada possível, porque nenhum período se junta ao vizinho.

## Rotas de leitura

Cada conexão pede de novo assim que recebe a resposta. Os valores são a mediana de 5 rodadas de 1,5 segundo, alternadas entre as rotas.

| Rota | Conexões | req/s | p50 | p95 | p95 por rodada | CPU API | CPU carga | Erros |
| --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: |
| `/healthz` | 1 | 759 | 1,2 ms | 2,3 ms | 2,0 a 2,4 | 77% | 12% | 0 |
| `/healthz` | 50 | 1.027 | 42,7 ms | 77,2 ms | 50,5 a 93,7 | 100% | 14% | 0 |
| `disponibilidade` | 1 | 325 | 2,8 ms | 4,7 ms | 3,8 a 5,4 | 65% | 7% | 0 |
| `disponibilidade` | 30 | 555 | 48,9 ms | 66,3 ms | 63,0 a 98,8 | 100% | 8% | 0 |
| `cotacao` | 1 | 365 | 2,4 ms | 4,0 ms | 3,6 a 4,9 | 71% | 7% | 0 |
| `cotacao` | 30 | 591 | 45,8 ms | 62,8 ms | 52,0 a 96,3 | 100% | 9% | 0 |

**O limite é um núcleo de processador.** A API roda em um processo, e ele chega a 100% de um núcleo enquanto o gerador de carga usa até 14%. Com 30 conexões sem pausa, o p95 mede a fila na frente desse processo, não a consulta ao banco.

A máquina oscila. Em outras três execuções do mesmo dia, `disponibilidade` com 30 conexões ficou entre 333 e 442 req/s, com outros programas abertos ou com uma versão anterior do código.

## Disputa pelas mesmas noites

50 visitantes, cada um com o seu IP, pedem as mesmas três noites no mesmo instante.

| Disputas | Respostas em cada uma | Da largada à última resposta |
| ---: | --- | --- |
| 10 | 1 com HTTP 201 e 49 com HTTP 409 | 237 ms na mediana, 383 ms na pior |

## Sincronização e preços

| O que | Mediana | Menor e maior |
| --- | ---: | --- |
| Ler e gravar 3 calendários com 200 reservas novas | 47 ms | 45 a 71 ms |
| Ler e gravar os mesmos 3 calendários sem mudanças | 44 ms | 38 a 70 ms |
| Calcular 10.000 cotações em memória | 121 ms | 110 a 132 ms |

A sincronização foi medida em 10 rodadas, sem o tempo de baixar os arquivos. As cotações foram medidas em 5 rodadas.

## Metas da especificação

| Meta | Resultado | Atingida |
| --- | --- | --- |
| 50 pedidos simultâneos, 1 aceito e 49 recusados | 10 de 10 disputas | Sim |
| Nenhuma resposta 5xx sob carga | 0 erros | Sim |
| 3 calendários com 200 reservas em até 300 ms | 47 ms | Sim |
| 10.000 cotações em até 250 ms | 121 ms | Sim |
| `/healthz`, p95 abaixo de 15 ms em sequência | 2,3 ms | Sim |
| `/healthz`, p95 abaixo de 15 ms com 50 conexões | 77,2 ms | **Não** |
| `disponibilidade`, p95 abaixo de 25 ms com 30 conexões | 66,3 ms | **Não** |
| `cotacao`, p95 abaixo de 40 ms com 30 conexões | 62,8 ms | **Não** |

As três metas de p95 sob carga pedem mais do que um processo Python entrega neste notebook. Para responder 30 conexões sem pausa em 25 ms, ele precisaria de cerca de 1.200 respostas por segundo.

Elas ficaram em aberto de propósito. Mais processos aumentariam a vazão, mas o limite de pedidos por visitante vive na memória de um só. Para uma pousada de três chalés, 555 respostas por segundo sobram, e uma visita sozinha espera 2,8 ms.

## Peso da tela do hóspede

Medido no Chromium 161, pela API `performance` do navegador, com a página servida pelo Caddy.

| O que o navegador baixa na primeira visita | Comprimido | Aberto |
| --- | ---: | ---: |
| JavaScript | 80 kB | 242 kB |
| CSS | 3 kB | 9 kB |
| Duas fontes | 68 kB | 68 kB |

Só o React ocupa 67 kB do JavaScript. O painel da anfitriã é outra página, e o hóspede não baixa os 4 kB que são só dele. Na segunda visita, os arquivos vêm do cache, e só o HTML e a agenda passam pela rede.

## O que estas medidas não mostram

- O tempo que o visitante percebe, que inclui a rede e o HTTPS. Ele só pode ser medido com a API publicada.
- A comparação com o `disponibilidade.php`. O planejamento registrou de 46,6 a 53,8 ms com cache e de 391,1 a 411,4 ms sem cache, medidos em produção pela internet. Os dois números não se comparam com os desta página.
