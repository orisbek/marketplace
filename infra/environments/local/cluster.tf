# Kubernetes: kind (ноды — Docker-контейнеры). Аналог modules/k8s.
# Воркеры с метками зон, как ноды облака в ru-central1-a / ru-central1-d.

locals {
  # NodePort в кластере -> порт на localhost (вместо ALB и публичных адресов)
  host_ports = {
    catalog      = { node = 30081, host = 8081 }
    orders       = { node = 30082, host = 8082 }
    reviews      = { node = 30083, host = 8083 }
    minio_s3     = { node = 30900, host = 9000 } # presigned URL подписываются на localhost:9000
    minio_ui     = { node = 30901, host = 9001 }
    grafana      = { node = 30300, host = 3000 }
    prometheus   = { node = 30090, host = 9090 }
    alertmanager = { node = 30093, host = 9093 }
  }
  zones = ["zone-a", "zone-d"]
}

resource "kind_cluster" "this" {
  name           = var.cluster_name
  wait_for_ready = true

  kind_config {
    kind        = "Cluster"
    api_version = "kind.x-k8s.io/v1alpha4"

    node {
      role = "control-plane"

      dynamic "extra_port_mappings" {
        for_each = local.host_ports
        content {
          container_port = extra_port_mappings.value.node
          host_port      = extra_port_mappings.value.host
          protocol       = "TCP"
        }
      }
    }

    dynamic "node" {
      for_each = local.zones
      content {
        role   = "worker"
        labels = { "topology.kubernetes.io/zone" = node.value }
      }
    }
  }
}
