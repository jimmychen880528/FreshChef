# 鎖定 Python 依賴；不把 .env、開發工具或本機資料打包進映像。
FROM ghcr.io/astral-sh/uv:0.13.13 AS uv-bin
FROM python:3.12-slim AS build
COPY --from=uv-bin /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_PROJECT_ENVIRONMENT=/opt/venv UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project --python /usr/local/bin/python

FROM python:3.12-slim
ENV PATH="/opt/venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
RUN groupadd --gid 10001 freshchef && useradd --uid 10001 --gid 10001 --no-create-home freshchef \
    && mkdir -p /app/instance/avatars /var/lib/freshchef-m2 \
    && chown 10001:10001 /app/instance/avatars /var/lib/freshchef-m2
COPY --from=build /opt/venv /opt/venv
COPY backend/ backend/
COPY alembic/ alembic/
COPY alembic.ini ./
COPY database/ database/
COPY data/recipes/freshchef_catalog.json data/recipes/official_recipes.json data/recipes/
COPY docs/FreshChef_API_V1.3.5.yaml docs/W2_M2_API.yaml docs/
COPY scripts/ scripts/
COPY deploy/docker_runtime.py deploy/
COPY deploy/logging.json deploy/
USER 10001:10001
EXPOSE 8000
CMD ["python", "deploy/docker_runtime.py", "serve"]
