variable "env" {
  description = "Окружение (dev, prod)"
  type        = string
}

variable "network_id" {
  description = "ID сети VPC"
  type        = string
}

variable "hosts" {
  description = "Карта: зона -> ID private-подсети. Один хост на зону"
  type        = map(string)
}

variable "allowed_security_group_ids" {
  description = "SG, из которых разрешено подключение к БД (ноды k8s)"
  type        = list(string)
}

variable "allowed_cidrs" {
  description = "Подсети, из которых разрешено подключение к БД (Cloud Functions: 198.19.0.0/16)"
  type        = list(string)
  default     = []
}

variable "pg_version" {
  type    = string
  default = "17"
}

variable "resource_preset_id" {
  description = "Класс хоста (yc postgres resource-preset list)"
  type        = string
  default     = "s2.micro"
}

variable "disk_type_id" {
  type    = string
  default = "network-ssd"
}

variable "disk_size" {
  description = "ГБ"
  type        = number
  default     = 10
}

variable "backup_start_hour" {
  description = "Начало окна бэкапа, час UTC"
  type        = number
  default     = 22 # 01:00 МСК
}

variable "backup_retain_period_days" {
  description = "Сколько дней хранить автоматические бэкапы"
  type        = number
  default     = 7
}

variable "db_name" {
  type    = string
  default = "marketplace"
}

variable "db_user" {
  type    = string
  default = "marketplace"
}

variable "deletion_protection" {
  type    = bool
  default = false
}
