# Окружение local: та же архитектура, что dev/prod, но на ноутбуке и бесплатно.
# Вместо Yandex Cloud — kind (Kubernetes в Docker). Приложение здесь не деплоится:
# как и в облаке, это делает kustomize (devops/local/up.sh или CI), Terraform отвечает за платформу.

terraform {
  required_version = ">= 1.6"

  required_providers {
    kind = {
      source  = "tehcyx/kind"
      version = "~> 0.13"
    }
    helm = {
      source  = "hashicorp/helm"
      version = "~> 3.3"
    }
    kubernetes = {
      source  = "hashicorp/kubernetes"
      version = "~> 3.6"
    }
    # Custom resources (PostgreSQL CloudNativePG, ServiceMonitor, ...): в отличие от kubernetes_manifest
    # не требует доступа к API на этапе plan, поэтому кластер и ресурсы в нём создаются одним apply
    kubectl = {
      source  = "alekc/kubectl"
      version = "~> 3.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.9"
    }
  }

  # State локальный (terraform.tfstate в этом каталоге, в .gitignore): стенд у каждого свой.
  # В нём есть сгенерированные пароли — как и state облачных окружений, наружу не отдаём.
}

locals {
  k8s = {
    host                   = kind_cluster.this.endpoint
    client_certificate     = kind_cluster.this.client_certificate
    client_key             = kind_cluster.this.client_key
    cluster_ca_certificate = kind_cluster.this.cluster_ca_certificate
  }
}

provider "kubernetes" {
  host                   = local.k8s.host
  client_certificate     = local.k8s.client_certificate
  client_key             = local.k8s.client_key
  cluster_ca_certificate = local.k8s.cluster_ca_certificate
}

provider "helm" {
  kubernetes = local.k8s
}

provider "kubectl" {
  host                   = local.k8s.host
  client_certificate     = local.k8s.client_certificate
  client_key             = local.k8s.client_key
  cluster_ca_certificate = local.k8s.cluster_ca_certificate
  load_config_file       = false
}
