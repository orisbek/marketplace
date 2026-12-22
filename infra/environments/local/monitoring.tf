# Мониторинг и логи — аналог Yandex Monitoring + Cloud Logging (modules/monitoring в облаке).
# Prometheus, Alertmanager, Grafana (kube-prometheus-stack), Loki + Alloy, дашборд и алерты.

locals {
  monitoring = var.enable_monitoring ? 1 : 0
  mon_dir    = "${local.manifests}/monitoring"
}

resource "kubernetes_namespace_v1" "monitoring" {
  count = local.monitoring
  metadata {
    name = "monitoring"
  }
  depends_on = [kind_cluster.this]
}

resource "random_password" "grafana" {
  count   = local.monitoring
  length  = 16
  special = false
}

resource "kubernetes_secret_v1" "grafana_admin" {
  count = local.monitoring
  metadata {
    name      = "grafana-admin"
    namespace = kubernetes_namespace_v1.monitoring[0].metadata[0].name
  }
  data = {
    admin-user     = "admin"
    admin-password = random_password.grafana[0].result
  }
}

resource "helm_release" "kps" {
  # Неудачная установка удаляется: повторный apply начинает с чистого листа,
  # а не падает на "cannot re-use a name that is still in use"
  atomic = true
  count  = local.monitoring
  name   = "kps"
  # OCI вместо https-репозитория: тот отдаёт индекс на десятки МБ, на медленной сети helm
  # не успевает его скачать ("Error locating chart ... context deadline exceeded")
  repository = "oci://ghcr.io/prometheus-community/charts"
  chart      = "kube-prometheus-stack"
  version    = "96.9.3"
  namespace  = kubernetes_namespace_v1.monitoring[0].metadata[0].name
  values     = [file("${local.mon_dir}/kube-prometheus-stack.values.yaml")]
  timeout    = 900

  depends_on = [kubernetes_secret_v1.grafana_admin]
}

resource "helm_release" "loki" {
  # Неудачная установка удаляется: повторный apply начинает с чистого листа,
  # а не падает на "cannot re-use a name that is still in use"
  atomic     = true
  count      = local.monitoring
  name       = "loki"
  repository = "https://grafana.github.io/helm-charts"
  chart      = "loki"
  version    = "7.7.0"
  namespace  = kubernetes_namespace_v1.monitoring[0].metadata[0].name
  values     = [file("${local.mon_dir}/loki.values.yaml")]
  timeout    = 600
}

resource "helm_release" "alloy" {
  # Неудачная установка удаляется: повторный apply начинает с чистого листа,
  # а не падает на "cannot re-use a name that is still in use"
  atomic     = true
  count      = local.monitoring
  name       = "alloy"
  repository = "https://grafana.github.io/helm-charts"
  chart      = "alloy"
  version    = "1.17.0"
  namespace  = kubernetes_namespace_v1.monitoring[0].metadata[0].name
  values     = [file("${local.mon_dir}/alloy.values.yaml")]

  depends_on = [helm_release.loki]
}

# Что собирать (ServiceMonitor, PodMonitor) и алерты: CRD ставит kube-prometheus-stack
data "kubectl_file_documents" "monitoring" {
  content = join("\n---\n", [
    file("${local.mon_dir}/scrape.yaml"),
    file("${local.mon_dir}/alerts.yaml"),
  ])
}

resource "kubectl_manifest" "monitoring" {
  for_each   = var.enable_monitoring ? data.kubectl_file_documents.monitoring.manifests : {}
  yaml_body  = each.value
  depends_on = [helm_release.kps, kubectl_manifest.namespace]
}

resource "kubernetes_config_map_v1" "dashboard" {
  count = local.monitoring
  metadata {
    name      = "marketplace-dashboard"
    namespace = kubernetes_namespace_v1.monitoring[0].metadata[0].name
    labels    = { grafana_dashboard = "1" } # подхватывает sidecar Grafana
  }
  data = {
    "marketplace.json" = file("${local.mon_dir}/marketplace-dashboard.json")
  }
}
