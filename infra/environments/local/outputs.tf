output "kube_context" {
  description = "Контекст kubectl"
  value       = kind_cluster.this.context_name
}

output "urls" {
  description = "Адреса стенда на localhost"
  value = merge(
    {
      catalog = "http://localhost:8081/docs"
      orders  = "http://localhost:8082/docs"
      reviews = "http://localhost:8083/docs"
      minio   = "http://localhost:9001"
    },
    var.enable_monitoring ? {
      grafana      = "http://localhost:3000/d/marketplace"
      prometheus   = "http://localhost:9090/alerts"
      alertmanager = "http://localhost:9093"
    } : {}
  )
}

output "grafana_admin_password" {
  description = "Пароль admin в Grafana: terraform output -raw grafana_admin_password"
  value       = var.enable_monitoring ? random_password.grafana[0].result : null
  sensitive   = true
}

output "minio_root_password" {
  description = "Пароль admin в консоли MinIO: terraform output -raw minio_root_password"
  value       = random_password.s3["root"].result
  sensitive   = true
}

output "db_password" {
  description = "Пароль пользователя marketplace в PostgreSQL"
  value       = random_password.db.result
  sensitive   = true
}
