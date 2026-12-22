# Платформа кластера: metrics-server (для HPA), оператор PostgreSQL, namespace приложения.

locals {
  repo_root = abspath("${path.module}/../../..")
  manifests = "${local.repo_root}/devops/local"
}

resource "helm_release" "metrics_server" {
  # Неудачная установка удаляется: повторный apply начинает с чистого листа,
  # а не падает на "cannot re-use a name that is still in use"
  atomic     = true
  name       = "metrics-server"
  repository = "https://kubernetes-sigs.github.io/metrics-server/"
  chart      = "metrics-server"
  version    = "3.14.0"
  namespace  = "kube-system"

  # kubelet в kind с самоподписанным сертификатом
  values = [yamlencode({ args = ["--kubelet-insecure-tls"] })]
}

resource "helm_release" "cnpg" {
  # Неудачная установка удаляется: повторный apply начинает с чистого листа,
  # а не падает на "cannot re-use a name that is still in use"
  atomic           = true
  name             = "cnpg"
  repository       = "https://cloudnative-pg.github.io/charts"
  chart            = "cloudnative-pg"
  version          = "0.30.0" # оператор 1.31.0
  namespace        = "cnpg-system"
  create_namespace = true
  wait             = true
}

resource "kubectl_manifest" "namespace" {
  yaml_body = file("${local.repo_root}/devops/k8s/namespace.yaml")
}
