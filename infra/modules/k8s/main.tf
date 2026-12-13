terraform {
  required_providers {
    yandex = { source = "yandex-cloud/yandex" }
  }
}

# ---------------------------------------------------------------------------
# Security Groups
# Правила по документации Managed Service for Kubernetes:
# https://yandex.cloud/ru/docs/managed-kubernetes/operations/connect/security-groups
# ---------------------------------------------------------------------------

# Общая группа для мастера и нод: служебный трафик кластера
resource "yandex_vpc_security_group" "main" {
  name        = "mp-k8s-main-${var.env}"
  description = "k8s: служебный трафик мастер <-> ноды, поды, сервисы"
  network_id  = var.network_id

  ingress {
    description       = "Проверки состояния сетевого балансировщика"
    protocol          = "TCP"
    predefined_target = "loadbalancer_healthchecks"
    from_port         = 0
    to_port           = 65535
  }

  ingress {
    description       = "Мастер <-> ноды и ноды <-> ноды"
    protocol          = "ANY"
    predefined_target = "self_security_group"
    from_port         = 0
    to_port           = 65535
  }

  ingress {
    description    = "Трафик подов и сервисов"
    protocol       = "ANY"
    v4_cidr_blocks = [var.cluster_ipv4_range, var.service_ipv4_range]
    from_port      = 0
    to_port        = 65535
  }

  ingress {
    description    = "ICMP из внутренних сетей (диагностика)"
    protocol       = "ICMP"
    v4_cidr_blocks = ["10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"]
  }

  egress {
    description    = "Исходящий трафик (registry, обновления — через NAT)"
    protocol       = "ANY"
    v4_cidr_blocks = ["0.0.0.0/0"]
    from_port      = 0
    to_port        = 65535
  }
}

# Доступ к API мастера (kubectl, CI)
resource "yandex_vpc_security_group" "master" {
  name        = "mp-k8s-master-${var.env}"
  description = "k8s: доступ к Kubernetes API"
  network_id  = var.network_id

  ingress {
    description    = "Kubernetes API"
    protocol       = "TCP"
    v4_cidr_blocks = var.master_allowed_cidrs
    port           = 443
  }

  ingress {
    description    = "Kubernetes API"
    protocol       = "TCP"
    v4_cidr_blocks = var.master_allowed_cidrs
    port           = 6443
  }
}

# NodePort-сервисы (для ALB)
resource "yandex_vpc_security_group" "nodes" {
  name        = "mp-k8s-nodes-${var.env}"
  description = "k8s: входящий трафик на NodePort"
  network_id  = var.network_id

  ingress {
    description    = "NodePort"
    protocol       = "TCP"
    v4_cidr_blocks = var.nodeport_allowed_cidrs
    from_port      = 30000
    to_port        = 32767
  }
}

# ---------------------------------------------------------------------------
# Кластер (зональный мастер)
# ---------------------------------------------------------------------------

resource "yandex_kubernetes_cluster" "this" {
  name       = "mp-k8s-${var.env}"
  network_id = var.network_id

  service_account_id      = var.cluster_service_account_id
  node_service_account_id = var.node_service_account_id

  cluster_ipv4_ranges = [var.cluster_ipv4_range]
  service_ipv4_range  = var.service_ipv4_range
  release_channel     = "STABLE"

  master {
    version = var.k8s_version

    zonal {
      zone      = var.master_zone
      subnet_id = var.master_subnet_id
    }

    # Публичный адрес только у мастера — для kubectl и CI. У нод публичных IP нет.
    public_ip = true

    security_group_ids = [
      yandex_vpc_security_group.main.id,
      yandex_vpc_security_group.master.id,
    ]

    maintenance_policy {
      auto_upgrade = true
      maintenance_window {
        start_time = "01:00" # UTC
        duration   = "3h"
      }
    }
  }
}

# ---------------------------------------------------------------------------
# Группа нод: private-подсети, без публичных IP
# ---------------------------------------------------------------------------

resource "yandex_kubernetes_node_group" "this" {
  cluster_id = yandex_kubernetes_cluster.this.id
  name       = "mp-ng-${var.env}"
  version    = var.k8s_version

  instance_template {
    platform_id = var.node_platform_id

    resources {
      cores         = var.node_cores
      memory        = var.node_memory
      core_fraction = var.node_core_fraction
    }

    boot_disk {
      type = "network-hdd"
      size = var.node_disk_size
    }

    scheduling_policy {
      preemptible = var.node_preemptible
    }

    network_interface {
      subnet_ids = values(var.node_subnets)
      nat        = false # без публичных IP, выход в интернет через NAT-шлюз VPC
      security_group_ids = [
        yandex_vpc_security_group.main.id,
        yandex_vpc_security_group.nodes.id,
      ]
    }

    container_runtime {
      type = "containerd"
    }
  }

  scale_policy {
    fixed_scale {
      size = var.node_count
    }
  }

  # Обновление нод «на месте»: сначала выводим ноду, потом поднимаем новую.
  # Квоты облака заняты почти целиком, лишнюю ноду при обновлении создать нельзя.
  deploy_policy {
    max_expansion   = var.node_max_expansion
    max_unavailable = var.node_max_unavailable
  }

  allocation_policy {
    dynamic "location" {
      for_each = keys(var.node_subnets)
      content {
        zone = location.value
      }
    }
  }

  maintenance_policy {
    auto_upgrade = true
    auto_repair  = true
    maintenance_window {
      start_time = "01:00" # UTC
      duration   = "3h"
    }
  }
}
