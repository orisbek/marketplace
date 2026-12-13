terraform {
  required_providers {
    yandex = { source = "yandex-cloud/yandex" }
    random = { source = "hashicorp/random" }
  }
}

# Доступ к БД только с нод k8s и из Cloud Functions, порт 6432 (пулер Managed PostgreSQL)
resource "yandex_vpc_security_group" "db" {
  name        = "mp-db-${var.env}"
  description = "PostgreSQL: доступ только с нод k8s и из Cloud Functions"
  network_id  = var.network_id

  dynamic "ingress" {
    for_each = var.allowed_security_group_ids
    content {
      description       = "PostgreSQL с нод k8s"
      protocol          = "TCP"
      security_group_id = ingress.value
      port              = 6432
    }
  }

  dynamic "ingress" {
    for_each = var.allowed_cidrs
    content {
      description    = "PostgreSQL из Cloud Functions"
      protocol       = "TCP"
      v4_cidr_blocks = [ingress.value]
      port           = 6432
    }
  }
}

resource "yandex_mdb_postgresql_cluster" "this" {
  name                = "mp-pg-${var.env}"
  environment         = var.env == "prod" ? "PRODUCTION" : "PRESTABLE"
  network_id          = var.network_id
  security_group_ids  = [yandex_vpc_security_group.db.id]
  deletion_protection = var.deletion_protection

  config {
    version = var.pg_version

    resources {
      resource_preset_id = var.resource_preset_id
      disk_type_id       = var.disk_type_id
      disk_size          = var.disk_size
    }

    # Автоматический бэкап каждый день в заданное окно
    backup_window_start {
      hours   = var.backup_start_hour
      minutes = 0
    }
    backup_retain_period_days = var.backup_retain_period_days
  }

  maintenance_window {
    type = "WEEKLY"
    day  = "SUN"
    hour = 2 # UTC
  }

  # По хосту в каждой зоне, без публичных IP
  dynamic "host" {
    for_each = var.hosts
    content {
      zone             = host.key
      subnet_id        = host.value
      assign_public_ip = false
    }
  }
}

resource "random_password" "db" {
  length  = 32
  special = false
}

resource "yandex_mdb_postgresql_user" "app" {
  cluster_id = yandex_mdb_postgresql_cluster.this.id
  name       = var.db_user
  password   = random_password.db.result
}

resource "yandex_mdb_postgresql_database" "app" {
  cluster_id = yandex_mdb_postgresql_cluster.this.id
  name       = var.db_name
  owner      = yandex_mdb_postgresql_user.app.name
}
