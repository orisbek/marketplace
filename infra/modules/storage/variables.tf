variable "env" {
  description = "Окружение (dev, prod)"
  type        = string
}

variable "folder_id" {
  description = "ID каталога"
  type        = string
}

variable "uploader_service_account_id" {
  description = "SA, чьим ключом catalog подписывает presigned URL (запись в raw-uploads)"
  type        = string
}

variable "functions_service_account_id" {
  description = "SA функции модерации (чтение raw-uploads, запись processed-data)"
  type        = string
}

variable "raw_expiration_days" {
  description = "Через сколько дней удалять временные загрузки из raw-uploads"
  type        = number
  default     = 7
}

variable "processed_cold_after_days" {
  description = "Через сколько дней переводить одобренные фото в холодное хранилище"
  type        = number
  default     = 30
}

variable "cors_allowed_origins" {
  description = "Origins фронтенда для загрузки из браузера по presigned URL"
  type        = list(string)
  default     = ["*"]
}
