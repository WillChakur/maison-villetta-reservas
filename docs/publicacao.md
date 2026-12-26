# Como publicar o sistema em um servidor

São duas instalações. A demonstração tem dados inventados e qualquer pessoa pode mexer nela. A da pousada recebe os pedidos de verdade. As duas usam as portas 80 e 443, então cada uma precisa do próprio servidor.

A demonstração está no ar em <https://reservas.nuvistudio.com.br> desde 23/12/2026, e o sistema da pousada, desde 24/12/2026. As duas instalações seguiram este guia. A cópia e a restauração do banco só foram testadas em um computador, com dados inventados.

## Antes de começar

- Tenha um servidor com Ubuntu 24.04, 1 GB de memória e as portas 80 e 443 abertas. Montar as telas chega a 640 MB, mais do que sobra em um servidor desse tamanho. Por isso o instalador da demonstração cria 1 GB de swap.
- Para o sistema da pousada, crie o swap e instale o Docker antes. Os comandos são os do começo de [instalar_demonstracao.sh](../infra/instalar_demonstracao.sh).
- Crie um registro DNS do tipo `A` que aponte o subdomínio para o servidor. Não crie um `AAAA`: em IPv6 o Docker pode esconder o endereço do visitante, e o limite de pedidos contaria todos como um só.

## Publicar a demonstração

Crie um servidor vazio com Ubuntu 24.04 e aponte o subdomínio para ele. Depois rode o instalador no servidor. Ele instala o Docker, baixa o projeto em `/opt/reservas` e põe a demonstração no ar:

```sh
curl -fsSLO https://raw.githubusercontent.com/WillChakur/maison-villetta-reservas/main/infra/instalar_demonstracao.sh
sudo DOMINIO=demonstracao.exemplo.com.br sh instalar_demonstracao.sh
```

O Caddy pede o certificado HTTPS sozinho. Abra `https://demonstracao.exemplo.com.br` no celular, fora do Wi-Fi de casa, faça um pedido e confirme no painel com a senha que a tela mostra. Depois reinicie o servidor. A demonstração volta sozinha, com os seis pedidos de exemplo.

Os dados recomeçam às 4h, no horário de Brasília. Para limpar antes disso:

```sh
sudo docker compose -f /opt/reservas/infra/compose.demo.yml restart pedidos-de-exemplo
```

O banco da demonstração não precisa de cópia de segurança, porque tudo nele é recriado. Para atualizar, rode o instalador de novo.

### Na AWS Lightsail

A demonstração usa o plano de 1 GB, que custava US$ 7 por mês em dezembro de 2026. A instalação levou 91 segundos.

1. Ao criar a conta, use o cadastro avançado. O simples põe quem mora no Brasil em um servidor de Ohio.
2. Crie a instância na região de São Paulo, com Ubuntu 24.04 sem aplicativos, e envie a sua chave SSH pública.
3. Em **Networking**, prenda um IP fixo. Sem ele, o endereço muda quando a instância é desligada.
4. Em **Firewall rules**, adicione HTTPS. O Lightsail só abre as portas 22 e 80.
5. Crie o registro `A` com o IP fixo e rode o instalador.
6. Rode `sudo apt upgrade` e reinicie. A demonstração voltou sozinha em 26 segundos.

## Publicar o sistema da pousada

Este caminho põe as telas e a API no ar, no mesmo endereço, ao lado do `disponibilidade.php`. O PHP continua atendendo o site até você decidir trocar. Separe os links secretos das agendas do Airbnb, do Booking e do Google de cada chalé.

Você pode começar só com o Airbnb. Deixe vazio no `.env` o link da agenda que ainda não existe. Quando ela existir, preencha o link e repita o passo 3. As reservas que já estão no banco continuam lá.

### 1. Baixe o projeto no servidor

```sh
git clone <endereço do repositório> reservas
cd reservas
cp .env.exemplo .env
chmod 600 .env
```

### 2. Preencha o `.env`

Gere um valor diferente para a senha do banco e para cada token:

```sh
python3 -c "import secrets; print(secrets.token_urlsafe(32))"
```

Escolha a senha da anfitriã. O comando pergunta a senha e escreve a linha para o `.env`:

```sh
python3 src/reservas/sessao.py
```

Guarde a senha em um gerenciador. O servidor só conhece o resultado do `scrypt`, que não volta a ser a senha.

Em `ORIGENS_PERMITIDAS`, escreva o endereço do site, com `https://` e sem barra no final. O navegador bloqueia a chamada do site se esse valor estiver errado.

O link do Booking sai da extranet, em **Tarifas e disponibilidade** e depois **Sincronizar calendários**. Exporte só as reservas. No arquivo do Booking, uma noite reservada e uma noite fechada à mão têm o mesmo nome, e o sistema trataria as duas como reserva.

### 3. Inicie os serviços

```sh
docker compose -f infra/compose.prod.yml --env-file .env up -d --build --wait
```

O comando falha com o nome da variável se faltar alguma no `.env`. O Caddy pede o certificado HTTPS sozinho na primeira visita.

### 4. Confira

```sh
curl -fsS https://reservas.exemplo.com.br/healthz
```

A resposta tem `"banco":"ok"` e `"emDia":true` em cada agenda. A tela do hóspede abre em `https://reservas.exemplo.com.br` e o painel da anfitriã, em `https://reservas.exemplo.com.br/painel/`. Se uma agenda falhou, veja o motivo com `docker compose -f infra/compose.prod.yml --env-file .env logs api`.

### 5. Compare com o site atual

Rode do seu computador:

```sh
uv run python scripts/comparar_sombra.py \
    https://maisonvilleta.com.br/disponibilidade.php \
    https://reservas.exemplo.com.br/api/v1/disponibilidade
```

O script sai com 0 quando os três chalés são iguais, com 1 quando alguma noite difere e com 2 quando um lado não respondeu. Uma reserva nova pode aparecer em um lado minutos antes do outro. Se houver diferença, espere 15 minutos e rode de novo.

O script também acusa as noites vendidas no Booking, se o `calendarios.php` do site não tiver esses links. Acrescente os links nele antes de comparar.

Só troque o site depois de dois dias sem diferenças. A resposta tem o mesmo formato da atual, então a troca é o endereço dentro do `fetch` da página `/reservar/`.

### 6. Ligue o calendário ao Airbnb, ao site e ao Booking

No calendário de cada chalé no Airbnb, importe o endereço dele:

```text
https://reservas.exemplo.com.br/calendarios/maison/<ICS_TOKEN_MAISON>.ics
```

O Airbnb passa a fechar as noites das reservas diretas confirmadas e dos bloqueios. Ele relê o calendário [a cada três horas](https://www.airbnb.com/help/article/99), ou na hora, se você clicar em **Atualizar calendário**. Clique depois de anotar uma venda para datas próximas. Até a releitura, alguém pode reservar as mesmas noites por lá.

Enquanto o site usa o PHP, acrescente o mesmo endereço à lista do chalé no `calendarios.php`. A página `/reservar/` passa a mostrar ocupadas as noites das reservas diretas e dos bloqueios, em até 20 minutos. Se o sistema sair do ar, ela deixa de mostrar as datas e avisa que a anfitriã confirma pelo WhatsApp.

Tente importar o mesmo endereço no Booking, em **Sincronizar calendários**. O autor de [um plugin de reservas](https://wpbookingcalendar.com/?p=5325) diz que o Booking recusa calendários de sites próprios desde março de 2025. Se ele recusar, importe no Booking o calendário do Airbnb e veja se as datas fechadas vêm junto.

Antes de receber pedidos, bloqueie no painel uma noite diferente em cada chalé e confira se ela fecha em todos os lugares. Noites diferentes mostram se um link foi parar no chalé errado. No Airbnb, olhe a página pública do anúncio, porque o calendário que ele exporta não mostra as noites que vieram de outro calendário. Uma noite que continua aberta em um dos lugares pode ser vendida duas vezes. No fim, libere as três no painel.

Na pousada, este teste passou no site e no Airbnb em 24/12/2026. O Booking ainda não foi testado.

### 7. Ligue o app da pousada

O app lê por qual canal cada chalé foi ocupado. Dê a ele o endereço do sistema e o valor de `APP_TOKEN`. Para conferir a resposta:

```sh
curl -fsS -H "Authorization: Bearer <APP_TOKEN>" \
    "https://reservas.exemplo.com.br/api/v1/ocupacoes?desde=2027-01-01"
```

Cada item tem o chalé, as datas e a `origem`, que é `airbnb`, `booking`, `google`, `direta` ou `bloqueio`. Sem `APP_TOKEN` no `.env`, a consulta responde 401.

### Usar o painel

Abra `https://reservas.exemplo.com.br/painel/` no celular e entre com a senha. A sessão vale 12 horas. Procure o código que chegou no WhatsApp e toque em **Confirmar** ou **Cancelar**.

O calendário fica no fim da página. Escolha a primeira noite e o dia em que o chalé fica livre. Depois toque em **Anotar reserva**, se você já fechou a venda por fora, ou em **Bloquear**, se o chalé vai ficar vazio. Para liberar um bloqueio, toque nele no calendário.

### Conferir os preços com o Airbnb

Faça isto uma vez por mês, e sempre que abrir um mês novo no Airbnb. Quem confere é uma pessoa. Os termos do Airbnb proíbem programas que leem o site.

1. Abra o calendário do anúncio no Airbnb e, em outra janela, a seção **Preços** do painel.
2. Escolha o chalé e compare os meses que estão abertos lá. Os preços em verde foram copiados do Airbnb.
3. Toque na noite que mudou, digite o valor que aparece no Airbnb e toque em **Guardar**. A escolha passa para a noite seguinte. Para mudar várias de uma vez, toque na primeira e na última.
4. Compare os descontos do anúncio com os do fim da página.

Digite o valor como ele aparece, sem descontar nada. O site mostra a mudança em até um minuto. O `precos.php` dele busca a lista em `https://reservas.exemplo.com.br/api/v1/precos` e guarda a última boa, para o caso de o sistema cair.

### Fazer e restaurar uma cópia do banco

As reservas diretas só existem neste banco. Agende a cópia diária e guarde o arquivo fora do servidor.

```sh
alias prod="docker compose -f infra/compose.prod.yml --env-file .env"
prod exec -T db pg_dump -U reservas reservas | gzip > reservas-$(date +%F).sql.gz
```

Para restaurar, pare a API e recrie o banco. **Este passo apaga as reservas atuais.**

```sh
prod stop api
prod exec -T db dropdb -U reservas --force reservas
prod exec -T db createdb -U reservas reservas
gunzip -c reservas-2027-01-10.sql.gz | prod exec -T db psql -U reservas -d reservas -q -v ON_ERROR_STOP=1
prod start api
```

### Atualizar ou voltar uma versão

Atualize com `git pull` e repita o passo 3. Para voltar, use `git checkout <commit anterior>` e repita o passo 3. O banco fica em um volume. Quando inicia, a API só acrescenta a ele o que falta, e a versão anterior continua abrindo.

Não volte para uma versão de antes do Booking. Ela ignora essa agenda e mostra livres as noites vendidas lá.
