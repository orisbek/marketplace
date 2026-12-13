"""Cloud Function: авто-модерация фото товаров (Vision SafeSearch / moderation).

Точка входа: index.handler. Вызывается триггером Object Storage на создание
объекта в бакете raw-uploads (префикс products/). Логика - в moderation.py.

Переменные окружения:
    DATABASE_URL         PostgreSQL (тот же, что у catalog)
    S3_PROCESSED_BUCKET  бакет processed-data для одобренных фото
    AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY  статический ключ SA для Object Storage
    FOLDER_ID            каталог (нужен Vision только при авторизации пользователем)
    ADULT_THRESHOLD, GRUESOME_THRESHOLD  пороги отклонения, по умолчанию 0.5
IAM-токен для Vision берётся из context.token (сервисный аккаунт функции,
роль ai.vision.user).
"""

import json
import os

from moderation import S3Storage, Settings, VisionClient, log, parse_event, process_object


def _iam_token(context) -> str:
    token = getattr(context, "token", None) or {}
    if isinstance(token, dict) and token.get("access_token"):
        return token["access_token"]
    # Локальный запуск: yc iam create-token
    return os.environ["YC_IAM_TOKEN"]


def handler(event, context):
    settings = Settings.from_env()
    vision = VisionClient(_iam_token(context), folder_id=settings.folder_id)
    storage = S3Storage()

    results = {}
    for bucket, key in parse_event(event):
        try:
            results[key] = process_object(
                bucket, key, settings=settings, storage=storage, vision=vision
            )
        except Exception as e:
            # Исключение наружу: триггер повторит вызов, после лимита - в DLQ
            log("ERROR", "moderation failed", bucket=bucket, key=key, error=repr(e))
            raise
    return {"statusCode": 200, "body": json.dumps(results, ensure_ascii=False)}
