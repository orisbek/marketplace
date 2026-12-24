"""Presigned URL для загрузки фото в бакет raw-uploads (Object Storage, S3 API).

Ключи доступа берутся из стандартных AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY
(статический ключ сервисного аккаунта с правом на запись в бакет).
Подпись считается локально, сетевых запросов при выдаче URL нет.
"""

import os
from functools import lru_cache

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, NoCredentialsError


class StorageNotConfigured(Exception):
    pass


def raw_bucket() -> str:
    return os.getenv("S3_RAW_BUCKET", "")


def upload_url_ttl() -> int:
    return int(os.getenv("UPLOAD_URL_TTL", "900"))


@lru_cache
def _client():
    return boto3.client(
        "s3",
        endpoint_url=os.getenv("S3_ENDPOINT_URL", "https://storage.yandexcloud.net"),
        region_name=os.getenv("S3_REGION", "ru-central1"),
        config=Config(signature_version="s3v4"),
    )


def presign_put(key: str, content_type: str) -> str:
    bucket = raw_bucket()
    if not bucket:
        raise StorageNotConfigured("S3_RAW_BUCKET не задан")
    try:
        return _client().generate_presigned_url(
            "put_object",
            Params={"Bucket": bucket, "Key": key, "ContentType": content_type},
            ExpiresIn=upload_url_ttl(),
        )
    except (NoCredentialsError, BotoCoreError) as e:
        raise StorageNotConfigured(str(e)) from e


def presign_get(key: str) -> str | None:
    """Ссылка на одобренное фото действует 15 минут. Бакет остаётся приватным."""
    bucket = os.getenv("S3_PROCESSED_BUCKET")
    if not bucket:
        return None
    return _client().generate_presigned_url(
        "get_object", Params={"Bucket": bucket, "Key": key}, ExpiresIn=900
    )
