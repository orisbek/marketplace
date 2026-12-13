variable "env" {
  description = "Окружение (dev, prod)"
  type        = string
}

variable "source_dir" {
  description = "Каталог с кодом функции (backend/functions/moderation)"
  type        = string
}

variable "service_account_id" {
  description = "SA функции: ai.vision.user, storage, vpc.user"
  type        = string
}

variable "invoker_service_account_id" {
  description = "SA триггера: functions.functionInvoker"
  type        = string
}

variable "network_id" {
  description = "Сеть VPC: функция ходит в БД по приватному адресу"
  type        = string
}

variable "raw_bucket" {
  description = "Бакет raw-uploads (источник событий)"
  type        = string
}

variable "processed_bucket" {
  description = "Бакет processed-data"
  type        = string
}

variable "database_url" {
  description = "postgresql://user:pass@host:6432/db?sslmode=require"
  type        = string
  sensitive   = true
}

variable "memory" {
  description = "Память функции, МБ"
  type        = number
  default     = 256
}

variable "timeout_seconds" {
  type    = number
  default = 60
}

variable "adult_threshold" {
  type    = number
  default = 0.5
}

variable "gruesome_threshold" {
  type    = number
  default = 0.5
}
