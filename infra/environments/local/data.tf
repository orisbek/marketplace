# Данные: PostgreSQL (аналог modules/db) и MinIO (аналог modules/storage), секреты приложения.
# Пароли генерирует Terraform — как в облаке, где пароль БД задаёт modules/db.

locals {
  ns           = "marketplace"
  database_url = "postgresql+psycopg://marketplace:${random_password.db.result}@mp-pg-rw:5432/marketplace"
}

resource "random_password" "db" {
  length  = 24
  special = false
}

resource "random_password" "s3" {
  for_each = toset(["root", "uploader", "moderation"])
  length   = 24
  special  = false
}

resource "random_password" "token" {
  for_each = toset(["internal", "webhook"])
  length   = 48
  special  = false
}

# ---------------------------------------------------------------------------
# PostgreSQL: CloudNativePG, primary + реплика на разных воркерах ("зонах")
# ---------------------------------------------------------------------------

resource "kubernetes_secret_v1" "pg_credentials" {
  metadata {
    name      = "mp-pg-credentials"
    namespace = local.ns
  }
  type = "kubernetes.io/basic-auth"
  data = {
    username = "marketplace"
    password = random_password.db.result
  }
  depends_on = [kubectl_manifest.namespace]
}

resource "kubectl_manifest" "postgres" {
  yaml_body = replace(
    file("${local.manifests}/postgres.yaml"),
    "/instances: \\d+/",
    "instances: ${var.db_instances}"
  )

  # apply ждёт, пока оператор поднимет все инстансы
  wait_for {
    condition {
      type   = "Ready"
      status = "True"
    }
  }
  timeouts {
    create = "15m"
  }

  depends_on = [helm_release.cnpg, kubernetes_secret_v1.pg_credentials]
}

# ---------------------------------------------------------------------------
# Object Storage: MinIO, бакеты raw-uploads / processed-data, пользователи с минимальными правами
# ---------------------------------------------------------------------------

resource "kubernetes_secret_v1" "minio" {
  metadata {
    name      = "minio-creds"
    namespace = local.ns
  }
  data = {
    ROOT_USER         = "admin"
    ROOT_PASSWORD     = random_password.s3["root"].result
    UPLOADER_KEY      = "uploader"
    UPLOADER_SECRET   = random_password.s3["uploader"].result
    MODERATION_KEY    = "moderation"
    MODERATION_SECRET = random_password.s3["moderation"].result
    WEBHOOK_TOKEN     = random_password.token["webhook"].result
  }
  depends_on = [kubectl_manifest.namespace]
}

data "kubectl_file_documents" "minio" {
  content = file("${local.manifests}/minio.yaml")
}

resource "kubectl_manifest" "minio" {
  for_each         = data.kubectl_file_documents.minio.manifests
  yaml_body        = each.value
  wait_for_rollout = true
  depends_on       = [kubernetes_secret_v1.minio]
}

# Job настройки бакетов: неизменяемый, при правке пересоздаётся
resource "kubectl_manifest" "minio_setup" {
  yaml_body = file("${local.manifests}/minio-setup.yaml")
  force_new = true

  wait_for {
    condition {
      type   = "Complete"
      status = "True"
    }
  }

  depends_on = [kubectl_manifest.minio]
}

# ---------------------------------------------------------------------------
# Секреты приложения (в облаке их создаёт администратор вручную, см. devops/k8s/README.md)
# ---------------------------------------------------------------------------

resource "kubernetes_secret_v1" "app" {
  metadata {
    name      = "marketplace-secrets"
    namespace = local.ns
  }
  data = {
    DATABASE_URL   = local.database_url
    INTERNAL_TOKEN = random_password.token["internal"].result
  }
  depends_on = [kubectl_manifest.namespace]
}

resource "kubernetes_secret_v1" "catalog_s3" {
  metadata {
    name      = "catalog-s3"
    namespace = local.ns
  }
  data = {
    AWS_ACCESS_KEY_ID     = "uploader"
    AWS_SECRET_ACCESS_KEY = random_password.s3["uploader"].result
  }
  depends_on = [kubectl_manifest.namespace]
}

resource "kubernetes_secret_v1" "moderation" {
  metadata {
    name      = "moderation-secrets"
    namespace = local.ns
  }
  data = {
    DATABASE_URL          = local.database_url
    AWS_ACCESS_KEY_ID     = "moderation"
    AWS_SECRET_ACCESS_KEY = random_password.s3["moderation"].result
    WEBHOOK_TOKEN         = random_password.token["webhook"].result
  }
  depends_on = [kubectl_manifest.namespace]
}
