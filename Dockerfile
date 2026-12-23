# syntax=docker/dockerfile:1

FROM python:3.13-slim AS construcao
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN uv sync --frozen --no-dev


FROM construcao AS testes
COPY --from=node:24-slim /usr/local/bin/node /usr/local/bin/node
RUN uv sync --frozen
COPY . .
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
CMD ["pytest"]


FROM construcao AS contrato
COPY scripts/contrato.py ./scripts/
RUN .venv/bin/python scripts/contrato.py /contrato.json


FROM node:24-slim AS telas
WORKDIR /telas
COPY telas/package.json telas/package-lock.json ./
RUN npm ci
COPY telas ./
# Os tipos vêm da API deste mesmo commit. Se um campo dela muda, a compilação das telas falha.
COPY --from=contrato /contrato.json ./
RUN npm run tipos
ARG WHATSAPP_NUMERO
# Só o infra/compose.demo.yml preenche. Com ela, as telas mostram a senha e não abrem o WhatsApp.
ARG SENHA_DA_DEMONSTRACAO
RUN VITE_WHATSAPP_NUMERO="$WHATSAPP_NUMERO" \
    VITE_SENHA_DA_DEMONSTRACAO="$SENHA_DA_DEMONSTRACAO" npm run build


FROM caddy:2-alpine AS web
COPY infra/Caddyfile /etc/caddy/Caddyfile
COPY --from=telas /telas/dist /srv


# A versão da imagem é a mesma do @playwright/test no package.json.
FROM mcr.microsoft.com/playwright:v1.66.1-noble AS testes-das-telas
WORKDIR /telas
COPY --from=telas /telas ./
CMD ["npx", "playwright", "test"]


FROM python:3.13-slim AS producao
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin api
WORKDIR /app
COPY --from=construcao /app ./
COPY sql ./sql
COPY dados ./dados
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
USER api
EXPOSE 8000
HEALTHCHECK --start-period=30s --start-interval=1s --interval=30s --timeout=5s \
    CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/healthz', timeout=4)"]
# Sem log de acesso: o endereço dos calendários exportados leva o token.
CMD ["uvicorn", "--factory", "reservas.main:iniciar", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
