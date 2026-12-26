# Decisões do projeto

Cada seção diz o que foi escolhido, por quê e o que comprova a escolha. Os testes citados estão em `tests/` e em `telas/testes/`. Alguns números vieram de protótipos que não estão neste repositório, e o texto avisa quando é o caso.

## O banco impede a reserva dupla, e uma trava evita o deadlock

Duas pessoas podem pedir as mesmas noites no mesmo segundo. Conferir antes de inserir não resolve, porque as duas conferem antes de qualquer uma gravar. Por isso a regra mora no PostgreSQL, na restrição de exclusão `diretas_sem_sobreposicao` de [001_esquema.sql](../sql/001_esquema.sql).

A restrição garante o resultado, mas não o tempo. Inserções simultâneas que se sobrepõem esperam umas pelas outras, e o PostgreSQL desfaz o impasse derrubando uma por segundo. Em um protótipo com 50 conexões, 7 de 8 rodadas terminaram em até 158 ms. A outra levou 48 segundos e teve 49 deadlocks.

Antes de gravar, a API pega uma trava por chalé com `pg_advisory_xact_lock`. No mesmo protótipo, as 8 rodadas passaram a terminar em até 310 ms.

O teste `test_50_pedidos_pelas_mesmas_noites_so_um_consegue` faz 20 disputas de 50 pedidos. Sem a trava, ele falhou em 8 de 8 execuções.

## A restrição vale só para o que nasce aqui

A primeira versão do esquema proibia sobreposição entre todas as origens. Ela quebrava em um caso comum, quando a anfitriã anota no Google Agenda uma estadia que a API já confirmou. O banco recusava o evento e a sincronização daquela agenda inteira falhava.

Uma reserva do Airbnb, do Booking ou do Google já aconteceu. Recusar o registro não desfaz a reserva, só esconde o conflito. Por isso as externas entram sempre, mesmo sobrepostas. A API confere a agenda externa quando o hóspede pede e de novo quando a anfitriã confirma.

Um bloqueio também nasce aqui. Ele é uma linha da mesma tabela, com a origem `bloqueio`, um código e as datas, sem hóspedes nem preço. A mesma restrição recusa um bloqueio em cima de uma reserva e uma reserva em cima de um bloqueio. `test_bloqueios_e_pedidos_no_mesmo_instante_so_um_consegue` disputa as mesmas noites com 25 de cada, e só um passa.

A venda que a anfitriã fechou por fora, como no WhatsApp, também nasce aqui. O painel a anota como uma reserva direta já confirmada, só com o chalé e as datas. Um bloqueio seguraria as mesmas noites, mas o app da pousada diria que o chalé está fechado, e não alugado. Quando a noite já está ocupada, o painel recusa, porque a anfitriã está ali e pode resolver o conflito na hora. Só essa reserva dispensa as pessoas e o preço. O pedido do hóspede precisa dos dois, porque é com eles que a anfitriã confere o sinal.

Sobra uma janela que o iCal não permite fechar. O Airbnb pode vender uma noite entre duas sincronizações, que acontecem a cada 15 minutos. Por isso o pedido só segura as datas, e quem confirma é a anfitriã.

## Um `CHECK` que resulta em `NULL` é aceito

No SQL, `pessoas BETWEEN 1 AND 2` com `pessoas` nulo resulta em `NULL`, e o PostgreSQL aceita a linha. Na primeira versão, um pedido sem número de pessoas e sem preço entrava no banco. Agora cada campo obrigatório tem um `IS NOT NULL` explícito, e `test_esquema.py` tenta gravar cada linha inválida.

## O dia da saída de um hóspede é o dia da entrada de outro

Uma estadia ocupa noites, não dias. Quem sai deixa o chalé até as 10h, e quem chega entra a partir das 14h. Por isso o banco guarda cada estadia como o intervalo `[entrada, saída)`, que inclui a entrada e deixa a saída de fora. Duas estadias que se encostam não se sobrepõem, e nenhuma regra especial precisa dizer isso.

A tela segue o mesmo intervalo. Depois que o hóspede marca a entrada, a primeira noite ocupada à frente continua disponível, só para a saída. Sem isso, ele não conseguiria reservar até a véspera de outra estadia, e a pousada perderia uma noite. `selecao.spec.ts` cobre os dois lados.

## O sinal repete o arredondamento do navegador

O hóspede vê o valor do sinal na página, calculado em JavaScript. A API grava o valor dela. Se os dois diferem em um centavo, a conversa com a anfitriã começa com uma dúvida.

O caminho que parece certo é `Decimal` com `ROUND_HALF_UP`, e ele diverge do navegador. Para um sinal de 50%, o resultado muda em 73.401 dos 3 milhões de totais entre R$ 0,01 e R$ 30.000,00. O primeiro é R$ 0,29, que dá 14 centavos no navegador e 15 no `Decimal`.

`calcular_sinal` repete a conta em ponto flutuante. Fora dela, todo valor é um inteiro em centavos.

`test_paridade_precos.py` executa no Node.js o JavaScript que o site publica e compara o resultado com o da API. A tabela atual só tem reais inteiros, e o total das noites copiadas do Airbnb sobe para o real inteiro. Então hoje os dois métodos dão o mesmo sinal. A diferença apareceria na primeira diária da tabela com centavos.

## O preço do Airbnb entra à mão

Uma noite aberta no Airbnb precisa custar o mesmo no site. Um programa que abrisse o anúncio e lesse o preço faria isso sozinho, mas os [termos do Airbnb](https://www.airbnb.com/help/article/2908) proíbem robôs e qualquer outro meio automático, no item 11.1, sem exceção para o próprio anúncio. Quem descumpre pode ter a conta suspensa. O iCal é uma função oficial de lá e continua em uso, mas só traz datas.

Por isso uma pessoa compara os dois calendários uma vez por mês e digita o que mudou, na seção **Preços** do painel. O desenho serve a essa conferência:

- O calendário do painel tem o mesmo formato do de lá e mostra o que o site cobra hoje em cada noite, já com o desconto de última hora, porque o do Airbnb também mostra assim. Dois números iguais querem dizer que não há nada a fazer.
- Depois de guardar uma noite, a escolha passa para a seguinte. Um mês inteiro se digita sem tirar a mão do teclado, e `precos.spec.ts` confere que nada se perde quando a resposta demora.
- Um valor abaixo de R$ 100 ou acima de R$ 5.000 é recusado. Quem esquece um zero descobre na hora, e não quando alguém reserva.

O banco guarda o preço cheio. Se a noite digitada está dentro do prazo da última hora, a API desfaz o desconto antes de gravar, e o arredondamento sempre volta ao valor digitado. Assim, mudar o desconto depois não exige digitar as noites de novo.

A conta segue o Airbnb: soma as noites, tira um desconto só e arredonda o total para cima. O de semana vale a partir de 7 noites, só quando a estadia inteira foi copiada de lá, e toma o lugar do de última hora. As noites sem preço copiado seguem a tabela da família, e uma estadia pode ter das duas.

O site faz a mesma conta no navegador, para mostrar o total sem esperar a API. `tests/paridade/conta_do_site.mjs` é o arquivo que ele publica, e as 9.966 estadias comparadas incluem 3.000 com preços sorteados, em centavos. Quatro erros postos de propósito na conta em Python fizeram o teste falhar, com 48 a 2.525 diferenças.

## Uma falha na agenda nunca libera datas

- O calendário precisa ter `BEGIN:VCALENDAR` e `END:VCALENDAR`. Um download cortado parece um calendário com menos reservas, e as que faltam seriam canceladas.
- Quando o download falha, continuam valendo as reservas da última sincronização boa.
- Quando uma agenda nunca respondeu, as rotas do hóspede devolvem 503. Dizer que tudo está livre seria pior.
- Quando uma agenda passa uma hora sem sincronizar, `/healthz` devolve 503.

O leitor de iCal segue as regras do `disponibilidade.php` que está no ar. `scripts/comparar_com_php.py` sorteia calendários e entrega os mesmos arquivos ao PHP e à API. Em 900 agendas com 14.845 noites ocupadas, não houve nenhuma diferença.

## No Booking, toda noite fechada conta como reserva

O calendário do Airbnb dá nomes diferentes à reserva e ao bloqueio feito à mão, e o leitor conta só a reserva. O do Booking usa `CLOSED - Not available` nos dois, segundo [um projeto que lê esse arquivo](https://github.com/tykeal/homeassistant-rental-control/pull/863) e [um guia de sincronização](https://scin.es/en/resources/in-depth/sync-airbnb-booking-reservations-ical-channel-manager-email/). Não há como separar, então tudo conta como reserva, para errar do lado seguro.

O preço é chamar de reserva do Booking uma noite que a pousada só fechou. A extranet deixa exportar só as reservas, e o [guia de publicação](publicacao.md) pede essa opção.

Nenhum arquivo real do Booking passou por aqui ainda. O exemplo em `tests/fixtures/booking_reservas.ics` segue a descrição dessas fontes.

## Uma pré-reserva vencida some sem tarefa periódica

A pré-reserva vale 30 minutos. As leituras comparam `expira_em` com o relógio, e as datas voltam a ficar livres no segundo seguinte.

A restrição de exclusão não pode usar `now()`. Por isso, toda escrita em um chalé antes marca como `expirada` as pré-reservas vencidas dele, na mesma transação. Uma versão anterior tinha uma varredura por minuto. Ela saiu porque removê-la não mudava nada que alguém pudesse perceber.

A primeira versão só marcava as vencidas ao criar um pedido, e não ao confirmar. Dois pedidos vencidos nas mesmas datas mostraram o defeito: as datas apareciam livres, e a confirmação do primeiro recebia 409 por causa do segundo. `test_pedido_expirado_volta_mesmo_se_outro_tambem_venceu_nas_mesmas_datas` cobre esse caso.

A lista da anfitriã mostra os pedidos vencidos, porque o sinal costuma chegar depois dos 30 minutos. Ela ainda pode confirmar se ninguém pegou as datas. Sem confirmação, o pedido sai da lista em uma semana.

## Repetir a confirmação é seguro

A anfitriã usa o painel no celular. Ela pode tocar duas vezes, perder a conexão antes da resposta ou abrir o painel em outro aparelho. Nos três casos a API recebe a mesma confirmação mais de uma vez.

A rota não inverte um estado, ela leva o pedido até `confirmada`. Quando ele já está lá, a API devolve a mesma reserva e não grava nada. A trava do chalé põe duas confirmações simultâneas em fila, e a segunda encontra o trabalho feito. Cancelar segue a mesma regra. `painel.spec.ts` dá dois toques em **Confirmar** e depois confirma o mesmo pedido em outra aba.

Anotar uma reserva e bloquear datas não têm essa propriedade, porque cada chamada criaria outra linha. Ali quem protege é a restrição do banco. A segunda chamada encontra as noites ocupadas e recebe 409.

## O painel ignora o toque que mirava outro pedido

A lista se atualiza sozinha a cada meio minuto. Um pedido novo entra no topo, e o botão **Confirmar** dele aparece onde estava o do pedido anterior. Quem ia tocar nesse instante confirmaria o hóspede errado, e uma reserva cancelada não volta.

Por isso o painel ignora **Confirmar** nos 700 milissegundos depois de uma mudança na lista. Cancelar abre uma pergunta com o nome do chalé e as datas, e o **Sim** dela segue a mesma espera. O tempo é uma estimativa de quanto alguém leva para reagir, não uma medida. Um teste para o relógio da página, faz o pedido novo chegar e toca no lugar antigo.

A lista também nunca é corrigida na tela. Depois de cada ação, o painel lê tudo de novo e descarta uma resposta mais velha que ainda estivesse a caminho.

## Depois de um reinício do banco, todas as conexões são trocadas

O pool testa cada conexão antes de entregá-la. Se ela morreu, ele espera 1 segundo para testar a próxima, depois 2, e assim por diante. Com várias conexões mortas, a primeira visita depois de um reinício esgotava o prazo de 3 segundos e recebia 503.

Agora a primeira conexão morta faz a API trocar todas de uma vez, com `pool.drain()`. A visita espera cerca de 1 segundo e recebe a resposta.

## Rotas assíncronas, em um processo só

O FastAPI manda as rotas síncronas para outra thread. A consulta ao banco leva tão pouco que a troca de thread custava mais que ela. Em um protótipo com 30 clientes, as rotas síncronas atenderam de 412 a 516 requisições por segundo e as assíncronas, de 1.140 a 1.245.

O limite de pedidos por visitante vive na memória. Com dois processos, cada um teria a sua contagem. Para usar mais de um, leve o contador para o PostgreSQL antes.

## A sessão da anfitriã fica em um cookie, e não no `localStorage`

Qualquer JavaScript que rode na página lê o `localStorage`. Se um pacote de terceiros for comprometido, ele leva a sessão embora. Um cookie `HttpOnly` não aparece em `document.cookie`, e o navegador o envia sozinho.

- `Secure` impede o envio sem HTTPS. O navegador abre exceção para `localhost`.
- `SameSite=Strict` impede que outro site aproveite a sessão para confirmar ou cancelar um pedido.
- `Path=/api/v1/admin` deixa o cookie fora das rotas do hóspede.

O cookie guarda a hora em que a sessão vence e uma assinatura HMAC-SHA256. A API confere os dois sem consultar o banco. A chave da assinatura é o próprio resultado do `scrypt`, então não há outro segredo para configurar, e trocar a senha encerra todas as sessões.

O preço dessa escolha é que **Sair** só apaga o cookie do navegador. Uma cópia dele valeria até completar 12 horas. Para derrubá-la antes, troque a senha.

O servidor recebe só o resultado do `scrypt`, em `ADMIN_SENHA_SCRYPT`. Se alguém colar a própria senha ali, a API não inicia e não mostra o valor. São cinco tentativas por endereço a cada 15 minutos, contadas antes do `scrypt`, que gasta 16 MiB em cada uma.

## O app da pousada só lê, com um token próprio

O app da pousada mostra se cada chalé foi alugado pelo Airbnb, pelo Booking ou pelo site. Ele é outro programa e consulta a API sozinho, fora do navegador. Com a senha da anfitriã, ele poderia confirmar e cancelar.

Por isso `GET /api/v1/ocupacoes` tem um token só dela, em `APP_TOKEN`. Quem copiar esse token vê datas e canais, sem nomes, valores nem códigos, e não muda nada. `test_o_token_do_app_nao_abre_o_painel` confere a separação.

As rotas do hóspede continuam sem dizer a origem. Elas juntam os períodos, e quem visita o site não fica sabendo por onde a pousada vende.

A resposta traz também a situação de cada agenda. Se a do Booking parar de responder, as reservas dela continuam na lista, e o app tem como avisar que podem estar velhas.

## A demonstração não divide o banco com a pousada

Quem visita o projeto precisa poder confirmar, cancelar e bloquear sem medo. A demonstração em `infra/compose.demo.yml` é outra instalação, com banco, senha e endereço próprios. Um banco só para as duas teria três problemas:

- A senha da demonstração aparece na tela. Qualquer pessoa cancelaria uma reserva de verdade.
- A limpeza das 4h apaga todos os pedidos. Um filtro errado levaria os reais junto.
- Um pedido de teste seguraria noites que um hóspede quer.

Ela também não recebe nada real para vazar. O Compose dela não lê o `.env`, as agendas são inventadas e o número do WhatsApp usa o DDD 00, que não existe.

A API é a mesma nos dois lugares e não sabe que está em uma demonstração. Só as telas mudam, e a escolha acontece quando a imagem é montada. A imagem da pousada não leva o aviso do topo, a senha nem a prévia da mensagem.

O código que apaga os pedidos fica em `scripts/demonstracao.py`, fora da imagem da API, e se recusa a rodar em um banco que não se chame `demonstracao`. Ele grava os exemplos pelas mesmas funções que atendem os hóspedes, então a restrição do banco vale para eles também. Um reinício no meio da limpeza só faz ela começar de novo.

Dois exemplos esperam o sinal até a próxima limpeza, e não por 30 minutos. Com o prazo normal, quase ninguém encontraria um pedido para confirmar. O pedido de quem visita vale os 30 minutos de sempre.

O painel aberto a qualquer um tem um preço. Alguém pode bloquear todas as datas ou encher o disco com pedidos, e o servidor da demonstração sofre com isso. A pousada, em outro servidor, não.

## Os segredos não chegam ao log

O link de uma agenda do Airbnb é secreto, porque quem o tem lê todas as reservas. O link que a API exporta também leva um token.

- O erro do httpx traz o endereço completo. A API guarda só o nome do erro ou o status HTTP.
- O httpx registra cada endereço em `INFO`, então o log dele fica em `WARNING`.
- O log de acesso do uvicorn fica desligado.
- O Caddy registra o endereço quando a API não responde. Um filtro no [Caddyfile](../infra/Caddyfile) corta o token.
- Uma senha ou um token que não foi configurado não abre nada.

## Os tipos das telas saem do contrato da API

O FastAPI descreve cada rota em `/openapi.json`. A imagem das telas gera esse contrato a partir do código Python do mesmo commit, e o `openapi-typescript` o transforma em tipos. Nenhum tipo de resposta foi escrito à mão.

Para conferir, o campo `sinal` ganhou outro nome no Python, sem nenhuma mudança nas telas. A compilação parou com cinco erros, um em cada lugar que usava o campo.

A disponibilidade tem duas formas, com e sem agenda ligada. No contrato elas são dois esquemas, separados pelo valor de `agenda`. O TypeScript só deixa ler `ocupado` depois que o código confere esse valor.

## As telas e a API ficam no mesmo endereço

O Caddy entrega os arquivos das telas e repassa `/api` e `/calendarios`. O navegador vê uma origem só, então as telas não precisam de liberação de CORS e o cookie da anfitriã pode ser `SameSite=Strict`.

A política de segurança do Caddy só aceita scripts, estilos e fontes do próprio endereço. As fontes vêm no pacote, e nenhum outro servidor sabe quem visitou a página.

## A agenda decide se a escolha ainda vale

Entre abrir o calendário e fazer o pedido, outra pessoa pode ficar com as datas. A tela não tenta adivinhar. Quando a API recusa, ela lê a agenda de novo e confere se a escolha ainda cabe. Se não cabe, a escolha sai e as noites aparecem ocupadas.

A mesma conferência serve para a troca de chalé. As datas acompanham o hóspede e voltam a valer quando ele retorna ao chalé em que estavam livres.

## Um erro inesperado não deixa a página em branco

Um erro não tratado faz o React apagar a tela. Aconteceu durante o desenvolvimento, quando o **Tentar de novo** funcionou e a página sumiu. O `scrollIntoView` do Chrome passou a devolver uma promessa, e o React a executou como se fosse uma função de limpeza. A causa foi corrigida, e agora qualquer erro desse tipo mostra uma frase que pede para recarregar.

## Só o site da pousada chama a API de fora

O PHP atual responde no mesmo endereço do site. O sistema vai ficar em um subdomínio, e para o navegador isso é outra origem. Sem uma liberação explícita, ele bloquearia a chamada da página `/reservar/`.

`ORIGENS_PERMITIDAS` lista os endereços liberados. A página publicada do site foi testada em um navegador contra a API. Ela marcou as mesmas noites nos três chalés, e a chamada de uma origem fora da lista foi bloqueada.

## Nenhum dado pessoal entra

`POST /api/v1/pedidos` aceita só o chalé, as datas e o número de pessoas. Um campo a mais, como nome ou telefone, recebe 422. A reserva que a anfitriã anota segue a mesma regra. Dos calendários externos, que trazem nomes e finais de telefone, a API guarda só o identificador e as datas. A conversa com o hóspede continua no WhatsApp.

O nome é opcional e fica no navegador. A tela o junta à mensagem que a API devolveu, e um teste confere que ele não aparece em nenhuma requisição.

## O que ficou de fora

- **Eventos recorrentes.** A API não expande `RRULE` nem `DURATION` do iCal, assim como o PHP atual. Uma reserva recorrente no Google conta só na primeira data.
- **A tabela da família no painel.** Os preços das noites que não vieram do Airbnb, as temporadas e o mínimo de noites são uma cópia do que o site publica. Quando eles mudarem lá, rode `scripts/extrair_do_site.py`.
- **Repetir o pedido depois de uma queda.** Se a conexão cair entre a gravação e a resposta, a pré-reserva existe e o hóspede não vê o código. Uma nova tentativa recebe 409 por até 30 minutos. Uma chave de idempotência resolveria, e a tela já oferece o WhatsApp nesse caso.
- **Ferramenta de migração.** O esquema são arquivos SQL numerados, e a API aplica todos quando inicia. Por isso cada um precisa poder repetir. O primeiro que não puder, como uma conversão de dados, pede uma ferramenta como o Alembic.
