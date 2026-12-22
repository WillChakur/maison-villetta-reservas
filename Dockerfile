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
