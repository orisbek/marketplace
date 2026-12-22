variable "cluster_name" {
  description = "Имя kind-кластера (контекст kubectl: kind-<имя>)"
  type        = string
  default     = "mp-local"
}

variable "enable_monitoring" {
  description = "Prometheus + Grafana + Alertmanager + Loki (~2 ГБ памяти)"
  type        = bool
  default     = true
}

variable "db_instances" {
  description = "Инстансов PostgreSQL: 2 = primary + реплика в другой зоне (failover)"
  type        = number
  default     = 2

  validation {
    condition     = var.db_instances >= 1 && var.db_instances <= 2
    error_message = "В kind два воркера (две зоны): от 1 до 2 инстансов."
  }
}
