variable "env" {
  description = "Окружение (dev/prod)"
  type        = string
}

variable "network_id" {
  description = "ID сети VPC"
  type        = string
}

variable "address_zone" {
  description = "Зона статического публичного IP"
  type        = string
  default     = "ru-central1-a"
}

variable "node_cidrs" {
  description = "CIDR подсетей нод k8s: только туда балансировщик ходит на NodePort"
  type        = list(string)
}
