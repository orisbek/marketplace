terraform {
  required_providers {
    yandex = { source = "yandex-cloud/yandex" }
  }
}

locals {
  # Сервисный аккаунт -> минимально необходимые роли на каталог
  base_accounts = {
    "k8s-cluster" = ["k8s.clusters.agent", "vpc.publicAdmin"]
    "k8s-nodes"   = ["container-registry.images.puller"]
    "functions"   = ["ai.vision.user", "storage.editor", "vpc.user"]
    "ci"          = ["container-registry.images.pusher", "k8s.cluster-api.editor"]
    # Ключ catalog для presigned URL: ролей на каталог нет, запись в raw-uploads - через ACL бакета
    "uploader" = []
    # Триггер Object Storage вызывает функцию модерации
    "triggers" = ["functions.functionInvoker"]
  }

  # ALB Ingress Controller: создаёт балансировщик по Ingress, берёт ноды в target group,
  # подключает статический IP и сертификат из Certificate Manager. Только там, где есть ALB.
  alb_accounts = var.alb_ingress ? {
    "alb-ingress" = [
      "alb.editor",
      "vpc.publicAdmin",
      "certificate-manager.certificates.downloader",
      "compute.viewer",
    ]
  } : {}

  accounts = merge(local.base_accounts, local.alb_accounts)

  # Плоская карта привязок: "<аккаунт>-<роль>" -> {account, role}
  bindings = merge([
    for account, roles in local.accounts : {
      for role in roles : "${account}-${role}" => {
        account = account
        role    = role
      }
    }
  ]...)
}

resource "yandex_iam_service_account" "this" {
  for_each = local.accounts

  name      = "mp-${each.key}-${var.env}"
  folder_id = var.folder_id
}

resource "yandex_resourcemanager_folder_iam_member" "this" {
  for_each = local.bindings

  folder_id = var.folder_id
  role      = each.value.role
  member    = "serviceAccount:${yandex_iam_service_account.this[each.value.account].id}"
}
