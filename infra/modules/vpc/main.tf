terraform {
  required_providers {
    yandex = { source = "yandex-cloud/yandex" }
  }
}

locals {
  # Подсети: public — для балансировщиков, private — для нод и функций
  subnets = {
    "public-a"  = { cidr = "10.0.1.0/24", zone = "ru-central1-a", private = false }
    "public-b"  = { cidr = "10.0.2.0/24", zone = "ru-central1-b", private = false }
    "private-a" = { cidr = "10.0.11.0/24", zone = "ru-central1-a", private = true }
    "private-b" = { cidr = "10.0.12.0/24", zone = "ru-central1-b", private = true }
    # ru-central1-b недоступна для Managed PostgreSQL (пресеты только в a/d/e/f),
    # поэтому вторая зона для БД и нод k8s — d
    "private-d" = { cidr = "10.0.13.0/24", zone = "ru-central1-d", private = true }
  }
}

resource "yandex_vpc_network" "this" {
  name = "mp-vpc-${var.env}"
}

# NAT-шлюз для выхода private-подсетей в интернет
resource "yandex_vpc_gateway" "nat" {
  name = "mp-nat-${var.env}"
  shared_egress_gateway {}
}

resource "yandex_vpc_route_table" "private" {
  name       = "mp-private-rt-${var.env}"
  network_id = yandex_vpc_network.this.id

  static_route {
    destination_prefix = "0.0.0.0/0"
    gateway_id         = yandex_vpc_gateway.nat.id
  }
}

resource "yandex_vpc_subnet" "this" {
  for_each = local.subnets

  name           = "mp-${each.key}-${var.env}"
  network_id     = yandex_vpc_network.this.id
  zone           = each.value.zone
  v4_cidr_blocks = [each.value.cidr]
  # Таблица маршрутов только для private
  route_table_id = each.value.private ? yandex_vpc_route_table.private.id : null
}
