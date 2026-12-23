# 与默认库使用同一主版本的转储工具，外接库可按服务端版本指定客户端镜像。
ARG PG_TOOLS_IMAGE=pgvector/pgvector:pg16
FROM ${PG_TOOLS_IMAGE} AS pgtools
RUN cp "/usr/lib/postgresql/$PG_MAJOR/bin/pg_dump" "/usr/lib/postgresql/$PG_MAJOR/bin/pg_restore" /tmp/

FROM python:3.13-slim-trixie AS backend
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PATH=/srv/app/.venv/bin:$PATH UV_PYTHON_DOWNLOADS=never
COPY --from=pgtools /tmp/pg_dump /tmp/pg_restore /usr/local/bin/
RUN apt-get update && apt-get install --no-install-recommends -y libpq5 liblz4-1 libzstd1 zlib1g ca-certificates && rm -rf /var/lib/apt/lists/* \
    && pg_dump --version && pg_restore --version \
    && pip install --no-cache-dir uv==0.12.1 \
    && useradd --create-home --uid 10001 lullomi \
    && install -d -o lullomi -g lullomi -m 0700 /srv/files /srv/backups
WORKDIR /srv/app
COPY apps/lullomi-server/pyproject.toml apps/lullomi-server/uv.lock ./
RUN uv sync --locked --no-dev --no-install-project --no-cache
COPY apps/lullomi-server/manage.py ./
COPY apps/lullomi-server/config/ ./config/
COPY apps/lullomi-server/common/ ./common/
COPY apps/lullomi-server/domains/ ./domains/
COPY apps/lullomi-server/adapters/ ./adapters/
COPY apps/lullomi-server/worker/ ./worker/
USER 10001:10001
RUN python -c "import django, psycopg, uvicorn, sys, importlib.util as u; assert sys.prefix == '/srv/app/.venv' and u.find_spec('pytest') is None"
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "config.asgi:application", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--no-proxy-headers"]

FROM --platform=$BUILDPLATFORM node:24-slim AS frontend
WORKDIR /build
COPY apps/lullomi-web/package.json apps/lullomi-web/package-lock.json ./
RUN npm ci --include=dev --no-fund --no-audit
COPY apps/lullomi-web/index.html apps/lullomi-web/tsconfig.json apps/lullomi-web/vite.config.ts ./
COPY apps/lullomi-web/src/ ./src/
RUN npm run build

FROM backend AS site
COPY --from=frontend /build/dist/ /srv/web/
ENV LULLOMI_WEB_ROOT=/srv/web

# 默认只构建后端。整站由 compose.web.yaml 显式选择 site。
FROM backend AS runtime
