"""Общая инфраструктура сервиса: логи, метрики, request id, БД, идентификация, вызовы соседей.

Файл одинаковый в catalog, orders и reviews (каждый сервис собирается отдельным
образом, поэтому общий пакет не используется). Меняете здесь - меняйте во всех трёх.
"""

import contextvars
import hmac
import json
import logging
import os
import time
import uuid
from collections.abc import Iterator
from functools import lru_cache
from typing import Annotated, Any, Generic, TypeVar

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from pydantic import BaseModel
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

SERVICE_NAME = os.getenv("SERVICE_NAME", "catalog")

# ---------------------------------------------------------------------------
# Логи: JSON в stdout (Cloud Logging), у каждой строки request_id
# ---------------------------------------------------------------------------

request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        data: dict[str, Any] = {
            "level": record.levelname,
            "service": SERVICE_NAME,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": request_id_var.get(),
        }
        data.update(getattr(record, "fields", {}))
        if record.exc_info:
            data["exception"] = self.formatException(record.exc_info)
        return json.dumps(data, ensure_ascii=False, default=str)


def setup_logging() -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), handlers=[handler], force=True)
    # Строку на каждый исходящий запрос не пишем: вызываемый сервис логирует его сам
    logging.getLogger("httpx").setLevel(logging.WARNING)


logger = logging.getLogger(SERVICE_NAME)

# ---------------------------------------------------------------------------
# Метрики Prometheus (/metrics): RPS, ошибки 5xx, время ответа.
# path - шаблон маршрута (/products/{product_id}), а не реальный URL: иначе на каждый id
# появлялся бы новый временной ряд. Имя сервиса добавляет сборщик (метка service/job).
# ---------------------------------------------------------------------------

HTTP_REQUESTS = Counter(
    "http_requests_total", "HTTP-запросы по маршруту и коду ответа", ["method", "path", "status"]
)
HTTP_LATENCY = Histogram(
    "http_request_duration_seconds",
    "Время обработки HTTP-запроса",
    ["method", "path"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5),
)


def route_template(request: Request) -> str:
    route = request.scope.get("route")
    return getattr(route, "path", None) or "unmatched"


# ---------------------------------------------------------------------------
# БД
# ---------------------------------------------------------------------------


def database_url() -> str:
    return os.getenv("DATABASE_URL", "postgresql+psycopg://mp:mp@localhost:5432/mp")


@lru_cache
def get_engine() -> Engine:
    # pool_pre_ping: после переключения мастера Managed PostgreSQL (failover)
    # старые соединения отбрасываются, а не отдают ошибку клиенту.
    return create_engine(
        database_url(),
        pool_pre_ping=True,
        pool_recycle=1800,
        pool_size=int(os.getenv("DB_POOL_SIZE", "5")),
        max_overflow=int(os.getenv("DB_MAX_OVERFLOW", "10")),
    )


def get_session() -> Iterator[Session]:
    with Session(get_engine()) as session:
        yield session


DbSession = Annotated[Session, Depends(get_session)]

# ---------------------------------------------------------------------------
# Идентификация. Auth-сервиса в проекте нет: пользователь передаётся заголовком
# X-User-Id (UUID). Вызовы между сервисами - по X-Internal-Token.
# ---------------------------------------------------------------------------


def current_user(x_user_id: Annotated[uuid.UUID | None, Header()] = None) -> uuid.UUID:
    if x_user_id is None:
        raise HTTPException(401, "Нужен заголовок X-User-Id (UUID пользователя)")
    return x_user_id


def optional_user(x_user_id: Annotated[uuid.UUID | None, Header()] = None) -> uuid.UUID | None:
    return x_user_id


CurrentUser = Annotated[uuid.UUID, Depends(current_user)]
OptionalUser = Annotated[uuid.UUID | None, Depends(optional_user)]


def internal_token() -> str:
    return os.getenv("INTERNAL_TOKEN", "")


def require_internal(x_internal_token: Annotated[str | None, Header()] = None) -> None:
    expected = internal_token()
    if expected and not hmac.compare_digest(x_internal_token or "", expected):
        raise HTTPException(403, "Неверный X-Internal-Token")


# ---------------------------------------------------------------------------
# Вызовы соседних сервисов
# ---------------------------------------------------------------------------


class UpstreamError(Exception):
    """Ошибка, которую нужно вернуть клиенту как есть (статус + текст)."""

    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


@lru_cache
def http_client() -> httpx.Client:
    # retries повторяет только неудачные подключения (запрос не отправлен),
    # поэтому безопасен и для POST. Одной попытки хватает, чтобы пережить
    # перезапуск пода за Service, и не затягивает ответ, если сосед лежит.
    return httpx.Client(
        timeout=float(os.getenv("HTTP_TIMEOUT", "3")),
        transport=httpx.HTTPTransport(retries=1),
    )


def call_service(name: str, base_url: str, method: str, path: str, **kwargs: Any) -> httpx.Response:
    headers = {"X-Request-ID": request_id_var.get(), "X-Internal-Token": internal_token()}
    try:
        return http_client().request(method, f"{base_url}{path}", headers=headers, **kwargs)
    except httpx.HTTPError as e:
        logger.error(
            "upstream call failed",
            extra={"fields": {"upstream": name, "path": path, "error": repr(e)}},
        )
        raise UpstreamError(503, f"Сервис {name} недоступен") from e


def error_detail(response: httpx.Response) -> str:
    try:
        detail = response.json().get("detail")
    except ValueError:
        detail = None
    return detail if isinstance(detail, str) else response.text[:200]


# ---------------------------------------------------------------------------
# Пагинация
# ---------------------------------------------------------------------------

T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int


# ---------------------------------------------------------------------------
# Приложение: middleware, health/ready, обработчики ошибок
# ---------------------------------------------------------------------------

# Пробы и сбор метрик не логируем и не считаем в метриках
_QUIET_PATHS = {"/health", "/ready", "/metrics"}


def create_app(title: str) -> FastAPI:
    setup_logging()
    app = FastAPI(title=title)

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex
        token = request_id_var.set(rid)
        start = time.perf_counter()
        try:
            try:
                response = await call_next(request)
            except Exception:
                logger.exception(
                    "unhandled error",
                    extra={"fields": {"method": request.method, "path": request.url.path}},
                )
                response = JSONResponse({"detail": "Внутренняя ошибка сервера"}, status_code=500)
            response.headers["X-Request-ID"] = rid
            if request.url.path not in _QUIET_PATHS:
                elapsed = time.perf_counter() - start
                path = route_template(request)
                HTTP_REQUESTS.labels(request.method, path, str(response.status_code)).inc()
                HTTP_LATENCY.labels(request.method, path).observe(elapsed)
                level = logging.ERROR if response.status_code >= 500 else logging.INFO
                logger.log(
                    level,
                    "request",
                    extra={
                        "fields": {
                            "method": request.method,
                            "path": request.url.path,
                            "status": response.status_code,
                            "duration_ms": round(elapsed * 1000, 1),
                        }
                    },
                )
            return response
        finally:
            request_id_var.reset(token)

    @app.exception_handler(UpstreamError)
    async def upstream_error(_: Request, exc: UpstreamError):
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)

    @app.get("/metrics", include_in_schema=False)
    def metrics():
        """Метрики Prometheus. Наружу через Ingress не публикуется (белый список путей)."""
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    @app.get("/health", tags=["service"])
    def health():
        """Liveness: процесс жив."""
        return {"status": "ok", "service": SERVICE_NAME}

    @app.get("/ready", tags=["service"])
    def ready():
        """Readiness: есть соединение с БД."""
        try:
            with get_engine().connect() as conn:
                conn.execute(text("SELECT 1"))
        except Exception as e:
            logger.error("db not ready", extra={"fields": {"error": repr(e)}})
            return JSONResponse({"status": "unavailable", "service": SERVICE_NAME}, 503)
        return {"status": "ok", "service": SERVICE_NAME}

    return app
