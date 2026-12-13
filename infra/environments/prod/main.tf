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

# Kubernetes: зональный мастер в ru-central1-a, ноды в private-подсетях a/d без публичных IP
module "k8s" {
  source = "../../modules/k8s"
  env    = var.env

  network_id       = module.vpc.network_id
  master_zone      = "ru-central1-a"
  master_subnet_id = module.vpc.subnet_ids["private-a"]
  node_subnets = {
    "ru-central1-a" = module.vpc.subnet_ids["private-a"]
    "ru-central1-d" = module.vpc.subnet_ids["private-d"]
  }

  cluster_service_account_id = module.iam.service_account_ids["k8s-cluster"]
  node_service_account_id    = module.iam.service_account_ids["k8s-nodes"]

  node_count         = 3
  node_memory        = 6 # квота compute.instanceMemory: 16 ГБ на зону (dev 4 + prod 2×6)
  node_core_fraction = 100

  # Роли SA должны быть выданы до создания кластера
  depends_on = [module.iam]
}

# PostgreSQL: 2 хоста в зонах a и d, доступ только с нод k8s
module "db" {
  source = "../../modules/db"
  env    = var.env

  network_id = module.vpc.network_id
  hosts = {
    "ru-central1-a" = module.vpc.subnet_ids["private-a"]
    "ru-central1-d" = module.vpc.subnet_ids["private-d"]
  }
  allowed_security_group_ids = [module.k8s.node_security_group_id]

  resource_preset_id        = "s3-c2-m8"
  disk_size                 = 20
  backup_retain_period_days = 14
  deletion_protection       = true
}
