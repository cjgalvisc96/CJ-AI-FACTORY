# One image for every control-plane process and for sandboxes; the command selects the role.
FROM python:3.12-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-default-groups --group observability --no-install-project
COPY src ./src
RUN uv sync --frozen --no-dev --no-default-groups --group observability --no-editable

FROM python:3.12-slim
# git is the sandbox's only tool besides Python; nothing else is installed on purpose.
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 10001 --create-home --home-dir /home/factory factory
COPY --from=build /app/.venv /app/.venv
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
USER 10001
WORKDIR /home/factory
EXPOSE 8080 9090
CMD ["factory-api"]
