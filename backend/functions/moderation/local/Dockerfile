# syntax=docker/dockerfile:1
# Модерация для локального стенда. Контекст сборки — backend/functions/moderation:
#   docker build -f backend/functions/moderation/local/Dockerfile backend/functions/moderation

FROM python:3.12-slim AS builder
ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /build
COPY requirements.txt ./
COPY local/requirements.txt ./local/
RUN pip install --prefix=/install -r local/requirements.txt

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    OMP_NUM_THREADS=2
WORKDIR /app
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin appuser
COPY --from=builder /install /usr/local
COPY moderation.py ./
COPY local/__init__.py local/local_vision.py local/server.py ./local/
USER 10001
EXPOSE 8080
CMD ["python", "-m", "local.server"]
