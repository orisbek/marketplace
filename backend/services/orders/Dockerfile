# syntax=docker/dockerfile:1

# --- builder: собираем зависимости отдельно, в финальный образ не попадают pip-кэш и build-инструменты
FROM python:3.12-slim AS builder
ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /build
COPY requirements.txt .
RUN pip install --prefix=/install -r requirements.txt

# --- runtime
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
WORKDIR /app
# Числовой UID: Kubernetes с runAsNonRoot проверяет именно его
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin appuser
COPY --from=builder /install /usr/local
COPY alembic.ini ./
COPY migrations ./migrations
COPY app ./app
USER 10001
EXPOSE 8000
# Миграции (RUN_MIGRATIONS=true по умолчанию), затем uvicorn
CMD ["python", "-m", "app.entrypoint"]
