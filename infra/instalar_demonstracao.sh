#!/bin/sh
# Instala o Docker em um Ubuntu vazio e põe a demonstração no ar. Rodar de novo atualiza.
# Aponte o DNS para o servidor antes, e rode como root:
#   DOMINIO=reservas.exemplo.com.br sh instalar_demonstracao.sh
set -eu
: "${DOMINIO:?diga o endereço, como DOMINIO=reservas.exemplo.com.br}"

PASTA=/opt/reservas
REPOSITORIO=https://github.com/WillChakur/maison-villetta-reservas.git

# Um servidor recém-criado se atualiza sozinho nos primeiros minutos e segura o apt.
export DEBIAN_FRONTEND=noninteractive
apt-get -o DPkg::Lock::Timeout=300 -q update
apt-get -o DPkg::Lock::Timeout=300 -qy install docker.io docker-compose-v2 docker-buildx git

if [ -d "$PASTA" ]; then
	git -C "$PASTA" pull --ff-only
else
	git clone "$REPOSITORIO" "$PASTA"
fi

echo "DOMINIO=$DOMINIO" > "$PASTA/infra/.env"
docker compose -f "$PASTA/infra/compose.demo.yml" up -d --build --wait
