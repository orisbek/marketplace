terraform {
  required_version = ">= 1.6"
  required_providers {
    yandex = { source = "yandex-cloud/yandex" }
  }

  backend "s3" {
    endpoints = { s3 = "https://storage.yandexcloud.net" }
    bucket    = "mp-tfstate-orisbek-2026"
    region    = "ru-central1"
    key       = "prod/terraform.tfstate"

    skip_region_validation      = true
    skip_credentials_validation = true
    skip_requesting_account_id  = true
    skip_s3_checksum            = true
  }
}

provider "yandex" {
  cloud_id  = var.cloud_id
  folder_id = var.folder_id
  zone      = var.zone
}

# Сервисные аккаунты и роли
module "iam" {
  source    = "../../modules/iam"
  folder_id = var.folder_id
  env       = var.env
}

# Сеть, подсети, NAT
module "vpc" {
  source = "../../modules/vpc"
  env    = var.env
}

# Container Registry
module "registry" {
  source = "../../modules/registry"
  env    = var.env
}
