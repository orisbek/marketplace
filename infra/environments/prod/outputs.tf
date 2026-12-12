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
