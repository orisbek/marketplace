output "address" {
  description = "Публичный IP балансировщика"
  value       = local.ip
}

output "hostname" {
  description = "Имя для Ingress host и сертификата (<ip>.sslip.io)"
  value       = local.hostname
}

output "security_group_id" {
  description = "SG балансировщика (аннотация ingress.alb.yc.io/security-groups)"
  value       = yandex_vpc_security_group.alb.id
}

output "certificate_id" {
  description = "ID сертификата в Certificate Manager (secretName: yc-certmgr-cert-id-<id>)"
  value       = yandex_cm_certificate.alb.id
}
