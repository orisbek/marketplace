terraform {
  required_providers {
    yandex = { source = "yandex-cloud/yandex" }
    tls    = { source = "hashicorp/tls" }
  }
}

# ---------------------------------------------------------------------------
# Внешняя точка входа: Application Load Balancer.
# Сам балансировщик и маршруты создаёт ALB Ingress Controller по Ingress из devops/k8s,
# здесь - то, что должно жить дольше контроллера: адрес, SG, сертификат.
# ---------------------------------------------------------------------------

# Статический публичный IP: не меняется при пересоздании Ingress/контроллера
resource "yandex_vpc_address" "alb" {
  name = "mp-alb-${var.env}"

  external_ipv4_address {
    zone_id = var.address_zone
  }
}

locals {
  ip = yandex_vpc_address.alb.external_ipv4_address[0].address
  # Своего домена нет: sslip.io резолвит <a-b-c-d>.sslip.io в a.b.c.d.
  # Ingress требует host (по нему ALB выбирает сертификат через SNI).
  hostname = "${replace(local.ip, ".", "-")}.sslip.io"
}

# Наружу открыты только 80 (редирект на HTTPS) и 443
resource "yandex_vpc_security_group" "alb" {
  name        = "mp-alb-${var.env}"
  description = "ALB: 80/443 из интернета, к нодам только NodePort"
  network_id  = var.network_id

  ingress {
    description    = "HTTP (редирект на HTTPS)"
    protocol       = "TCP"
    port           = 80
    v4_cidr_blocks = ["0.0.0.0/0"]
  }

  ingress {
    description    = "HTTPS"
    protocol       = "TCP"
    port           = 443
    v4_cidr_blocks = ["0.0.0.0/0"]
  }

  ingress {
    description       = "Проверки состояния узлов балансировщика"
    protocol          = "TCP"
    port              = 30080
    predefined_target = "loadbalancer_healthchecks"
  }

  egress {
    description    = "К NodePort-сервисам на нодах k8s (трафик и health checks)"
    protocol       = "TCP"
    from_port      = 30000
    to_port        = 32767
    v4_cidr_blocks = var.node_cidrs
  }
}

# Самоподписанный сертификат (домена нет), импортируется в Certificate Manager.
# Ключ хранится в tfstate (бакет с шифрованием и ограниченным доступом).
resource "tls_private_key" "alb" {
  algorithm = "RSA"
  rsa_bits  = 2048
}

resource "tls_self_signed_cert" "alb" {
  private_key_pem = tls_private_key.alb.private_key_pem

  subject {
    common_name  = local.hostname
    organization = "marketplace ${var.env}"
  }

  dns_names    = [local.hostname]
  ip_addresses = [local.ip]

  validity_period_hours = 24 * 365
  # За 30 дней до истечения terraform apply перевыпустит сертификат
  early_renewal_hours = 24 * 30

  allowed_uses = ["key_encipherment", "digital_signature", "server_auth"]
}

resource "yandex_cm_certificate" "alb" {
  name        = "mp-alb-${var.env}"
  description = "Самоподписанный сертификат ALB (${local.hostname})"

  self_managed {
    certificate = tls_self_signed_cert.alb.cert_pem
    private_key = tls_private_key.alb.private_key_pem
  }
}
