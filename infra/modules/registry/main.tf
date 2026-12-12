terraform {
  required_providers {
    yandex = { source = "yandex-cloud/yandex" }
  }
}

# Container Registry для образов сервисов
resource "yandex_container_registry" "this" {
  name = "mp-registry-${var.env}"
}
