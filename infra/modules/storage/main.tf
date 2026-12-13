terraform {
  required_providers {
    yandex = { source = "yandex-cloud/yandex" }
    random = { source = "hashicorp/random" }
  }
}

# Имена бакетов глобально уникальны: добавляем случайный суффикс (стабилен в state)
resource "random_id" "suffix" {
  byte_length = 3
}

locals {
  suffix = random_id.suffix.hex
}

# ---------------------------------------------------------------------------
# raw-uploads: исходные фото от продавцов (presigned PUT), вход для модерации
# ---------------------------------------------------------------------------

resource "yandex_storage_bucket" "raw" {
  bucket    = "mp-raw-uploads-${var.env}-${local.suffix}"
  folder_id = var.folder_id

  # Бакет приватный: анонимного доступа нет, права - через ACL конкретным SA (ниже)
  anonymous_access_flags {
    read        = false
    list        = false
    config_read = false
  }

  # Загрузка из браузера по presigned URL
  cors_rule {
    allowed_methods = ["PUT"]
    allowed_origins = var.cors_allowed_origins
    allowed_headers = ["*"]
    max_age_seconds = 3600
  }

  # Временные файлы: удаляются через 7 дней (одобренные к этому моменту уже в processed-data)
  lifecycle_rule {
    id      = "expire-temporary-uploads"
    enabled = true
    expiration {
      days = var.raw_expiration_days
    }
  }

  lifecycle_rule {
    id                                     = "abort-incomplete-multipart"
    enabled                                = true
    abort_incomplete_multipart_upload_days = 1
  }
}

# ---------------------------------------------------------------------------
# processed-data: фото, прошедшие модерацию
# ---------------------------------------------------------------------------

resource "yandex_storage_bucket" "processed" {
  bucket    = "mp-processed-data-${var.env}-${local.suffix}"
  folder_id = var.folder_id

  anonymous_access_flags {
    read        = false
    list        = false
    config_read = false
  }

  # Старше 30 дней - в холодное хранилище (дешевле, фото редко читают повторно)
  lifecycle_rule {
    id      = "cold-after-30-days"
    enabled = true
    transition {
      days          = var.processed_cold_after_days
      storage_class = "COLD"
    }
  }
}

# ---------------------------------------------------------------------------
# ACL: права на бакеты выдаются конкретным сервисным аккаунтам
# ---------------------------------------------------------------------------

resource "yandex_storage_bucket_grant" "raw" {
  bucket = yandex_storage_bucket.raw.bucket

  # catalog подписывает presigned PUT ключом uploader.
  # Object Storage не принимает WRITE без READ (501 NotImplemented), поэтому оба.
  grant {
    id          = var.uploader_service_account_id
    type        = "CanonicalUser"
    permissions = ["READ", "WRITE"]
  }

  # функция модерации читает загруженные фото
  grant {
    id          = var.functions_service_account_id
    type        = "CanonicalUser"
    permissions = ["READ"]
  }
}

resource "yandex_storage_bucket_grant" "processed" {
  bucket = yandex_storage_bucket.processed.bucket

  # функция модерации копирует одобренные фото
  grant {
    id          = var.functions_service_account_id
    type        = "CanonicalUser"
    permissions = ["READ", "WRITE"]
  }
}

# ---------------------------------------------------------------------------
# Статический ключ для catalog: подпись presigned URL на запись в raw-uploads.
# Значение уходит в K8s Secret (S3 ключи catalog), в репозиторий не попадает.
# ---------------------------------------------------------------------------

resource "yandex_iam_service_account_static_access_key" "uploader" {
  service_account_id = var.uploader_service_account_id
  description        = "catalog: presigned URL в ${yandex_storage_bucket.raw.bucket}"
}
