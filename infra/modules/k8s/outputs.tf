output "cluster_id" {
  description = "ID кластера k8s"
  value       = yandex_kubernetes_cluster.this.id
}

output "cluster_external_endpoint" {
  description = "Публичный адрес Kubernetes API"
  value       = yandex_kubernetes_cluster.this.master[0].external_v4_endpoint
}

output "node_group_id" {
  description = "ID группы нод"
  value       = yandex_kubernetes_node_group.this.id
}

output "node_security_group_id" {
  description = "SG, которая висит на нодах — используется для доступа к БД"
  value       = yandex_vpc_security_group.main.id
}
