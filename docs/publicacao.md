# Como publicar o sistema em um servidor

São duas instalações. A demonstração tem dados inventados e qualquer pessoa pode mexer nela. A da pousada recebe os pedidos de verdade. As duas usam as portas 80 e 443, então cada uma precisa do próprio servidor.

A demonstração, os passos 2 a 4 da pousada, a cópia e a restauração do banco foram testados em um computador, com `localhost` como domínio e agendas inventadas. Nenhum foi executado ainda em um servidor público.

## Antes de começar

- Tenha um servidor com Ubuntu 24.04, 1 GB de memória e as portas 80 e 443 abertas. A instalação da demonstração passou em um Ubuntu limitado a 768 MB, sem swap. Os programas chegaram a 551 MB enquanto as telas eram montadas.
- Para o sistema da pousada, instale antes o Docker com `sudo apt install docker.io docker-compose-v2 docker-buildx git`. O instalador da demonstração já faz isso.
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

## Publicar o sistema da pousada

Este caminho põe as telas e a API no ar, no mesmo endereço, ao lado do `disponibilidade.php`. O PHP continua atendendo o site até você decidir trocar. Separe os links secretos das agendas do Airbnb e do Google de cada chalé.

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

Só troque o site depois de dois dias sem diferenças. A resposta tem o mesmo formato da atual, então a troca é o endereço dentro do `fetch` da página `/reservar/`.

### 6. Ligue o calendário ao Airbnb

No calendário de cada chalé no Airbnb, importe o endereço dele:

```text
https://reservas.exemplo.com.br/calendarios/maison/<ICS_TOKEN_MAISON>.ics
```

O Airbnb passa a bloquear as datas das reservas diretas confirmadas. Ele busca o calendário no ritmo dele, não na hora.

### Confirmar ou cancelar um pedido

Abra `https://reservas.exemplo.com.br/painel/` no celular e entre com a senha. A sessão vale 12 horas. Procure o código que chegou no WhatsApp e toque em **Confirmar** ou **Cancelar**. A última parte da página bloqueia e libera datas.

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

Atualize com `git pull` e repita o passo 3. Para voltar, use `git checkout <commit anterior>` e repita o passo 3. O banco fica em um volume e não muda com a troca de versão.
