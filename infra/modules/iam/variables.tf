variable "folder_id" {
  description = "ID каталога"
  type        = string
}

variable "env" {
  description = "Окружение (dev, prod)"
  type        = string
}

variable "alb_ingress" {
  description = "Создать SA для ALB Ingress Controller (только в окружении с внешним входом)"
  type        = bool
  default     = false
}
