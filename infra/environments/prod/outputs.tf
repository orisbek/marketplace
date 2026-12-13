# outputs окружения
output "network_id" {
  value = module.vpc.network_id
}

output "subnet_ids" {
  value = module.vpc.subnet_ids
}

output "registry_id" {
  value = module.registry.registry_id
}

output "service_account_ids" {
  value = module.iam.service_account_ids
}

output "k8s_cluster_id" {
  value = module.k8s.cluster_id
}

output "k8s_external_endpoint" {
  value = module.k8s.cluster_external_endpoint
}

output "db_cluster_id" {
  value = module.db.cluster_id
}

output "db_host" {
  value = module.db.host_rw
}

output "db_password" {
  value     = module.db.db_password
  sensitive = true
}

output "raw_bucket" {
  value = module.storage.raw_bucket
}

output "processed_bucket" {
  value = module.storage.processed_bucket
}

output "uploader_access_key" {
  value = module.storage.uploader_access_key
}

output "uploader_secret_key" {
  value     = module.storage.uploader_secret_key
  sensitive = true
}

output "moderation_function_id" {
  value = module.functions.function_id
}

output "alb_address" {
  value = module.alb.address
}

output "alb_hostname" {
  value = module.alb.hostname
}

output "alb_security_group_id" {
  value = module.alb.security_group_id
}

output "alb_certificate_id" {
  value = module.alb.certificate_id
}

output "alb_subnet_ids" {
  description = "Подсети балансировщика (аннотация ingress.alb.yc.io/subnets)"
  value       = join(",", [module.vpc.subnet_ids["public-a"], module.vpc.subnet_ids["public-b"]])
}
