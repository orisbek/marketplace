terraform {
  required_providers {
    yandex  = { source = "yandex-cloud/yandex" }
    archive = { source = "hashicorp/archive" }
  }
}

# ---------------------------------------------------------------------------
# Код функции: zip из backend/functions/moderation (без тестов)
# ---------------------------------------------------------------------------

data "archive_file" "moderation" {
  type        = "zip"
  source_dir  = var.source_dir
  output_path = "${path.module}/.build/moderation-${var.env}.zip"
  excludes    = ["tests", "local", "__pycache__", "requirements-dev.txt", "pytest.ini", ".pytest_cache", ".ruff_cache"]
}

# Ключ для Object Storage (скачать из raw-uploads, скопировать в processed-data)
resource "yandex_iam_service_account_static_access_key" "functions" {
  service_account_id = var.service_account_id
  description        = "moderation: доступ к Object Storage"
}

resource "yandex_function" "moderation" {
  name               = "mp-moderation-${var.env}"
  description        = "Авто-модерация фото товаров (Vision moderation)"
  runtime            = "python312"
  entrypoint         = "index.handler"
  memory             = var.memory
  execution_timeout  = tostring(var.timeout_seconds)
  service_account_id = var.service_account_id
  user_hash          = data.archive_file.moderation.output_base64sha256

  content {
    zip_filename = data.archive_file.moderation.output_path
  }

  # В сети VPC функция получает адрес из 198.19.0.0/16 и видит БД по приватному адресу.
  # Доступ в интернет (Vision, Object Storage) сохраняется.
  connectivity {
    network_id = var.network_id
  }

  environment = {
    DATABASE_URL          = var.database_url
    S3_PROCESSED_BUCKET   = var.processed_bucket
    AWS_ACCESS_KEY_ID     = yandex_iam_service_account_static_access_key.functions.access_key
    AWS_SECRET_ACCESS_KEY = yandex_iam_service_account_static_access_key.functions.secret_key
    ADULT_THRESHOLD       = tostring(var.adult_threshold)
    GRUESOME_THRESHOLD    = tostring(var.gruesome_threshold)
  }
}

# ---------------------------------------------------------------------------
# Триггер: каждый новый объект raw-uploads/products/* -> функция
# ---------------------------------------------------------------------------

resource "yandex_function_trigger" "moderation" {
  name        = "mp-moderation-${var.env}"
  description = "Новое фото в ${var.raw_bucket} -> модерация"

  object_storage {
    bucket_id    = var.raw_bucket
    prefix       = "products/"
    create       = true
    batch_cutoff = 1
    batch_size   = 1
  }

  function {
    id                 = yandex_function.moderation.id
    service_account_id = var.invoker_service_account_id
    # Функция падает при временных сбоях (Vision, сеть) - триггер повторяет вызов
    retry_attempts = 3
    retry_interval = 10
  }
}
