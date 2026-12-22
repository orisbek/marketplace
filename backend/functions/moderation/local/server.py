"""HTTP-сервер модерации для локального стенда: аналог Cloud Function + триггера Object Storage.

MinIO отправляет webhook на POST /events при загрузке объекта в raw-uploads (префикс products/).
Каждый объект обрабатывается той же функцией process_object, что и в облаке.

Ответы для MinIO:
    200 — обработано (или пропущено);
    503 — временный сбой (БД, S3): MinIO оставит событие в очереди и повторит;
    401 — неверный токен (MINIO_NOTIFY_WEBHOOK_AUTH_TOKEN_<ID> у MinIO = WEBHOOK_TOKEN здесь).

Запуск: python -m local.server (из каталога backend/functions/moderation).
"""

from __future__ import annotations

import hmac
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import unquote_plus

from moderation import S3Storage, Settings, TransientError, Vision, log, process_object

from local.local_vision import NudeNetVision

CREATE_PREFIX = "s3:ObjectCreated:"


def parse_minio_event(body: dict[str, Any]) -> list[tuple[str, str]]:
    """(bucket, key) всех событий создания объекта. Ключ в событии MinIO URL-кодирован."""
    objects = []
    for record in body.get("Records") or []:
        event_name = record.get("eventName", "")
        s3 = record.get("s3") or {}
        bucket = (s3.get("bucket") or {}).get("name")
        key = (s3.get("object") or {}).get("key")
        if event_name.startswith(CREATE_PREFIX) and bucket and key:
            objects.append((bucket, unquote_plus(key)))
        else:
            log("INFO", "event skipped", event_name=event_name, bucket=bucket, key=key)
    return objects


class App:
    def __init__(self, settings: Settings, storage: Any, vision: Vision, token: str = ""):
        self.settings = settings
        self.storage = storage
        self.vision = vision
        self.token = token

    def authorized(self, header: str | None) -> bool:
        if not self.token:
            return True
        return hmac.compare_digest(header or "", f"Bearer {self.token}")

    def handle_event(self, body: dict[str, Any]) -> tuple[int, dict[str, str]]:
        results: dict[str, str] = {}
        for bucket, key in parse_minio_event(body):
            try:
                results[key] = process_object(
                    bucket, key, settings=self.settings, storage=self.storage, vision=self.vision
                )
            except TransientError as e:
                log("ERROR", "moderation failed, will retry", bucket=bucket, key=key, error=str(e))
                return 503, {"error": str(e)}
            except Exception as e:
                # БД недоступна и т.п. — тоже повторяем, а не теряем событие
                log("ERROR", "moderation failed", bucket=bucket, key=key, error=repr(e))
                return 503, {"error": repr(e)}
        return 200, results


def make_handler(app: App) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def _reply(self, status: int, payload: dict) -> None:
            data = json.dumps(payload, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:
            if self.path == "/health":
                self._reply(200, {"status": "ok"})
            else:
                self._reply(404, {"error": "not found"})

        def do_POST(self) -> None:
            if self.path != "/events":
                self._reply(404, {"error": "not found"})
                return
            if not app.authorized(self.headers.get("Authorization")):
                self._reply(401, {"error": "unauthorized"})
                return
            length = int(self.headers.get("Content-Length") or 0)
            try:
                body = json.loads(self.rfile.read(length) or b"{}")
            except json.JSONDecodeError:
                self._reply(400, {"error": "invalid json"})
                return
            status, payload = app.handle_event(body)
            self._reply(status, payload)

        def log_message(self, format: str, *args: Any) -> None:
            # Access-лог не нужен: события пишутся JSON-логами из moderation.log
            pass

    return Handler


def main() -> None:
    app = App(
        settings=Settings.from_env(),
        storage=S3Storage(),
        vision=NudeNetVision(),
        token=os.getenv("WEBHOOK_TOKEN", ""),
    )
    # Модель грузим при старте, а не на первом событии
    app.vision._get_detector()
    port = int(os.getenv("PORT", "8080"))
    log("INFO", "moderation server started", port=port)
    ThreadingHTTPServer(("0.0.0.0", port), make_handler(app)).serve_forever()


if __name__ == "__main__":
    main()
