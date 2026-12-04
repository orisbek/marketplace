# Запускается один раз с локальным state. Создаёт бакет для state остальных окружений.
terraform {
  required_version = ">= 1.6"
  required_providers {
    yandex = { source = "yandex-cloud/yandex" }
  }
}

provider "yandex" {
  cloud_id  = var.cloud_id
  folder_id = var.folder_id
  zone      = var.zone
  # Авторизация: переменная окружения YC_SERVICE_ACCOUNT_KEY_FILE (ключ sa-terraform)
}

variable "cloud_id" { type = string }
variable "folder_id" { type = string }
variable "zone" {
  type    = string
  default = "ru-central1-a"
}
variable "state_bucket_name" {
  type        = string
  description = "Глобально уникальное имя бакета для tfstate"
}

resource "yandex_storage_bucket" "tfstate" {
  bucket = var.state_bucket_name

  versioning {
    enabled = true
  }
}

output "state_bucket" {
  value = yandex_storage_bucket.tfstate.bucket
}
