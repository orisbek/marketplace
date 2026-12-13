terraform {
  required_version = ">= 1.6"
  required_providers {
    yandex = { source = "yandex-cloud/yandex" }
    tls    = { source = "hashicorp/tls" }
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

  alb_ingress = true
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

  # NodePort доступен только балансировщику (он живёт в public-подсетях)
  nodeport_allowed_cidrs = [module.vpc.subnet_cidrs["public-a"], module.vpc.subnet_cidrs["public-b"]]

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
  # Cloud Functions в сети VPC получают адреса из этого диапазона
  allowed_cidrs = ["198.19.0.0/16"]

  resource_preset_id        = "s3-c2-m8"
  disk_size                 = 20
  backup_retain_period_days = 14
  deletion_protection       = true
}

# Object Storage: raw-uploads (загрузки продавцов) и processed-data (после модерации)
module "storage" {
  source    = "../../modules/storage"
  env       = var.env
  folder_id = var.folder_id

  uploader_service_account_id  = module.iam.service_account_ids["uploader"]
  functions_service_account_id = module.iam.service_account_ids["functions"]

  depends_on = [module.iam]
}

# Cloud Function модерации фото + триггер на raw-uploads
module "functions" {
  source     = "../../modules/functions"
  env        = var.env
  source_dir = "${path.root}/../../../backend/functions/moderation"

  service_account_id         = module.iam.service_account_ids["functions"]
  invoker_service_account_id = module.iam.service_account_ids["triggers"]
  network_id                 = module.vpc.network_id

  raw_bucket       = module.storage.raw_bucket
  processed_bucket = module.storage.processed_bucket
  database_url = format(
    "postgresql://%s:%s@%s:%d/%s?sslmode=require",
    module.db.db_user, module.db.db_password, module.db.host_rw, module.db.port, module.db.db_name
  )

  depends_on = [module.iam]
}

# Внешний вход: статический IP, SG и TLS-сертификат для ALB.
# Сам ALB создаёт ALB Ingress Controller по Ingress из devops/k8s/overlays/prod.
# Только в prod и в одной зоне (2 ресурсные единицы, ~3 800 ₽/мес); в dev вход через port-forward.
module "alb" {
  source = "../../modules/alb"
  env    = var.env

  network_id   = module.vpc.network_id
  address_zone = "ru-central1-a"
  node_cidrs   = [module.vpc.subnet_cidrs["private-a"], module.vpc.subnet_cidrs["private-d"]]
}
