"""Авто-модерация фото товаров: Object Storage -> Vision (moderation) -> БД.

Поток для одного загруженного объекта raw-uploads/<raw_key>:
    1. найти фото в catalog.product_images по raw_key (его создаёт catalog при выдаче
       presigned URL); неизвестный ключ или уже проверенное фото - пропустить;
    2. скачать объект и отправить в Vision, классификатор "moderation";
    3. adult/gruesome выше порога -> rejected, иначе approved;
       одобренное фото копируется в processed-data;
    4. одной транзакцией: строка в image_moderations, статус фото, пересчёт статуса
       товара (если он ждёт модерации): все фото approved -> active,
       хотя бы одно rejected -> rejected.

Ошибки:
    TransientError (Vision/сеть/5xx) - исключение наружу, триггер повторит вызов;
    PermanentError (не картинка, слишком большой файл, 4xx от Vision) - фото
    отклоняется с текстом ошибки, чтобы товар не завис в pending_moderation.

Порядок блокировок - товар, потом фото - такой же, как в catalog, поэтому
параллельная работа функции и API не даёт deadlock.
"""

from __future__ import annotations

import base64
import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Protocol

import psycopg
from psycopg.types.json import Jsonb

VISION_URL = "https://vision.api.cloud.yandex.net/vision/v1/batchAnalyze"
CREATE_EVENT = "ObjectCreate"


# ---------------------------------------------------------------------------
# Логи: JSON в stdout, Cloud Logging разбирает level и message
# ---------------------------------------------------------------------------


def log(level: str, message: str, **fields: Any) -> None:
    print(
        json.dumps(
            {"level": level, "service": "moderation", "message": message, **fields},
            ensure_ascii=False,
            default=str,
        ),
        flush=True,
    )


# ---------------------------------------------------------------------------
# Настройки и ошибки
# ---------------------------------------------------------------------------


class TransientError(Exception):
    """Временный сбой: вызов нужно повторить."""


class PermanentError(Exception):
    """Повтор не поможет: фото отклоняется с этим текстом."""


@dataclass
class Settings:
    database_url: str
    processed_bucket: str
    folder_id: str = ""
    adult_threshold: float = 0.5
    gruesome_threshold: float = 0.5
    max_image_bytes: int = 10 * 1024 * 1024  # лимит Vision API

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            # Тот же DATABASE_URL, что у сервисов: драйвер SQLAlchemy psycopg не нужен
            database_url=os.environ["DATABASE_URL"].replace(
                "postgresql+psycopg://", "postgresql://"
            ),
            processed_bucket=os.environ["S3_PROCESSED_BUCKET"],
            folder_id=os.getenv("FOLDER_ID", ""),
            adult_threshold=float(os.getenv("ADULT_THRESHOLD", "0.5")),
            gruesome_threshold=float(os.getenv("GRUESOME_THRESHOLD", "0.5")),
            max_image_bytes=int(os.getenv("MAX_IMAGE_BYTES", str(10 * 1024 * 1024))),
        )


# ---------------------------------------------------------------------------
# Событие триггера
# ---------------------------------------------------------------------------


def parse_event(event: dict | str) -> list[tuple[str, str]]:
    """(bucket, key) всех событий создания объекта; остальные события пропускаются."""
    if isinstance(event, str):
        event = json.loads(event)
    objects = []
    for message in event.get("messages", []):
        event_type = message.get("event_metadata", {}).get("event_type", "")
        details = message.get("details", {})
        if CREATE_EVENT in event_type and details.get("object_id"):
            objects.append((details["bucket_id"], details["object_id"]))
        else:
            log("INFO", "event skipped", event_type=event_type, details=details)
    return objects


# ---------------------------------------------------------------------------
# Решение по оценкам Vision
# ---------------------------------------------------------------------------


@dataclass
class Decision:
    verdict: str  # approved | rejected
    scores: dict[str, float]
    raw_response: dict | None = None
    error: str | None = None
    reasons: list[str] = field(default_factory=list)


def decide(scores: dict[str, float], settings: Settings) -> Decision:
    reasons = []
    if scores.get("adult", 0.0) >= settings.adult_threshold:
        reasons.append("adult")
    if scores.get("gruesome", 0.0) >= settings.gruesome_threshold:
        reasons.append("gruesome")
    # text и watermarks сохраняются в scores, но фото не блокируют
    return Decision(verdict="rejected" if reasons else "approved", scores=scores, reasons=reasons)


# ---------------------------------------------------------------------------
# Vision API
# ---------------------------------------------------------------------------


class Vision(Protocol):
    def classify(self, image: bytes, mime_type: str) -> tuple[dict[str, float], dict]: ...


class VisionClient:
    """Vision batchAnalyze, классификатор moderation. Авторизация IAM-токеном SA функции."""

    def __init__(self, iam_token: str, folder_id: str = "", timeout: float = 15):
        self.iam_token = iam_token
        self.folder_id = folder_id
        self.timeout = timeout

    def classify(self, image: bytes, mime_type: str) -> tuple[dict[str, float], dict]:
        body: dict[str, Any] = {
            "analyzeSpecs": [
                {
                    "content": base64.b64encode(image).decode(),
                    "mimeType": mime_type,
                    "features": [
                        {"type": "CLASSIFICATION", "classificationConfig": {"model": "moderation"}}
                    ],
                }
            ]
        }
        if self.folder_id:
            body["folderId"] = self.folder_id
        request = urllib.request.Request(
            VISION_URL,
            data=json.dumps(body).encode(),
            headers={
                "Authorization": f"Bearer {self.iam_token}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                data = json.loads(response.read())
        except urllib.error.HTTPError as e:
            text = e.read().decode(errors="replace")[:500]
            if e.code in (400, 413, 415, 422):
                raise PermanentError(f"Vision отклонил изображение: HTTP {e.code} {text}") from e
            raise TransientError(f"Vision HTTP {e.code}: {text}") from e
        except (urllib.error.URLError, TimeoutError) as e:
            raise TransientError(f"Vision недоступен: {e}") from e
        return parse_vision_response(data), data


def parse_vision_response(data: dict) -> dict[str, float]:
    """results[0].results[0].classification.properties -> {name: probability}."""
    try:
        result = data["results"][0]
        if result.get("error"):
            raise PermanentError(f"Vision: {result['error'].get('message', result['error'])}")
        feature = result["results"][0]
        if feature.get("error"):
            raise PermanentError(f"Vision: {feature['error'].get('message', feature['error'])}")
        properties = feature["classification"]["properties"]
    except (KeyError, IndexError, TypeError) as e:
        raise TransientError(f"Неожиданный ответ Vision: {json.dumps(data)[:500]}") from e
    return {p["name"]: float(p.get("probability", 0.0)) for p in properties}


# ---------------------------------------------------------------------------
# Object Storage
# ---------------------------------------------------------------------------


class Storage(Protocol):
    def get(self, bucket: str, key: str) -> tuple[bytes, str]: ...

    def copy(self, src_bucket: str, key: str, dst_bucket: str) -> None: ...


class S3Storage:
    """Object Storage по S3 API. Ключи - AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY."""

    def __init__(self):
        import boto3
        from botocore.config import Config

        self.client = boto3.client(
            "s3",
            endpoint_url=os.getenv("S3_ENDPOINT_URL", "https://storage.yandexcloud.net"),
            region_name=os.getenv("S3_REGION", "ru-central1"),
            config=Config(signature_version="s3v4", retries={"max_attempts": 3}),
        )

    def get(self, bucket: str, key: str) -> tuple[bytes, str]:
        from botocore.exceptions import BotoCoreError, ClientError

        try:
            obj = self.client.get_object(Bucket=bucket, Key=key)
            return obj["Body"].read(), obj.get("ContentType", "")
        except ClientError as e:
            if e.response.get("Error", {}).get("Code") in ("NoSuchKey", "404"):
                raise PermanentError(f"Объект {bucket}/{key} не найден") from e
            raise TransientError(f"Object Storage: {e}") from e
        except BotoCoreError as e:
            raise TransientError(f"Object Storage: {e}") from e

    def copy(self, src_bucket: str, key: str, dst_bucket: str) -> None:
        from botocore.exceptions import BotoCoreError, ClientError

        try:
            self.client.copy_object(
                Bucket=dst_bucket, Key=key, CopySource={"Bucket": src_bucket, "Key": key}
            )
        except (BotoCoreError, ClientError) as e:
            raise TransientError(f"Копирование в {dst_bucket}: {e}") from e


# ---------------------------------------------------------------------------
# Обработка одного объекта
# ---------------------------------------------------------------------------

SUPPORTED_TYPES = {"image/jpeg", "image/png", "image/webp"}


def process_object(
    bucket: str, key: str, *, settings: Settings, storage: Storage, vision: Vision
) -> str:
    """Возвращает итог: approved | rejected | skipped:<причина>."""
    with psycopg.connect(settings.database_url) as conn:
        image = conn.execute(
            "SELECT id, product_id, moderation_status, content_type "
            "FROM catalog.product_images WHERE raw_key = %s",
            (key,),
        ).fetchone()
    if image is None:
        # Фото уже удалили или объект загружен в обход catalog
        log("WARNING", "image not found", bucket=bucket, key=key)
        return "skipped:unknown"
    image_id, product_id, status, content_type = image
    if status in ("approved", "rejected"):
        log("INFO", "already moderated", image_id=image_id, status=status)
        return "skipped:done"

    # Vision вызывается вне транзакции: не держим блокировки на время сетевого запроса
    decision = _moderate(bucket, key, content_type, settings, storage, vision)
    processed_key = None
    if decision.verdict == "approved":
        storage.copy(bucket, key, settings.processed_bucket)
        processed_key = key

    return _save(
        conn_url=settings.database_url,
        image_id=image_id,
        product_id=product_id,
        decision=decision,
        processed_key=processed_key,
    )


def _moderate(
    bucket: str,
    key: str,
    content_type: str | None,
    settings: Settings,
    storage: Storage,
    vision: Vision,
) -> Decision:
    try:
        data, stored_type = storage.get(bucket, key)
        mime_type = stored_type or content_type or ""
        if mime_type not in SUPPORTED_TYPES:
            raise PermanentError(f"Неподдерживаемый тип файла: {mime_type or 'неизвестен'}")
        if len(data) > settings.max_image_bytes:
            raise PermanentError(f"Файл {len(data)} байт больше лимита {settings.max_image_bytes}")
        scores, raw = vision.classify(data, mime_type)
    except PermanentError as e:
        log("WARNING", "image rejected without classification", key=key, error=str(e))
        return Decision(verdict="rejected", scores={}, error=str(e))
    decision = decide(scores, settings)
    decision.raw_response = raw
    return decision


def _save(
    *, conn_url: str, image_id, product_id, decision: Decision, processed_key: str | None
) -> str:
    with psycopg.connect(conn_url) as conn:
        product = conn.execute(
            "SELECT status FROM catalog.products WHERE id = %s FOR UPDATE", (product_id,)
        ).fetchone()
        image = conn.execute(
            "SELECT moderation_status FROM catalog.product_images WHERE id = %s FOR UPDATE",
            (image_id,),
        ).fetchone()
        if product is None or image is None:
            log("WARNING", "image deleted during moderation", image_id=image_id)
            return "skipped:deleted"
        if image[0] in ("approved", "rejected"):
            # Параллельный повтор того же события успел раньше
            return "skipped:done"

        conn.execute(
            "INSERT INTO catalog.image_moderations "
            "(image_id, verdict, scores, raw_response, error) VALUES (%s, %s, %s, %s, %s)",
            (
                image_id,
                decision.verdict,
                Jsonb(decision.scores),
                Jsonb(decision.raw_response) if decision.raw_response is not None else None,
                decision.error,
            ),
        )
        conn.execute(
            "UPDATE catalog.product_images SET moderation_status = %s, processed_key = %s "
            "WHERE id = %s",
            (decision.verdict, processed_key, image_id),
        )

        new_status = None
        if product[0] == "pending_moderation":
            statuses = {
                row[0]
                for row in conn.execute(
                    "SELECT moderation_status FROM catalog.product_images WHERE product_id = %s",
                    (product_id,),
                )
            }
            if "rejected" in statuses:
                new_status = "rejected"
            elif statuses == {"approved"}:
                new_status = "active"
            if new_status:
                conn.execute(
                    "UPDATE catalog.products SET status = %s WHERE id = %s",
                    (new_status, product_id),
                )

    log(
        "INFO",
        "image moderated",
        image_id=image_id,
        product_id=product_id,
        verdict=decision.verdict,
        reasons=decision.reasons,
        scores=decision.scores,
        product_status=new_status,
    )
    return decision.verdict
