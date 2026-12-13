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
