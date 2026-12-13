variable "env" {
  description = "Окружение (dev, prod)"
  type        = string
}

variable "network_id" {
  description = "ID сети VPC"
  type        = string
}

variable "master_zone" {
  description = "Зона зонального мастера"
  type        = string
  default     = "ru-central1-a"
}

variable "master_subnet_id" {
  description = "Подсеть мастера (в зоне master_zone)"
  type        = string
}

variable "node_subnets" {
  description = "Карта: зона -> ID private-подсети для нод"
  type        = map(string)
}

variable "cluster_service_account_id" {
  description = "SA кластера (k8s.clusters.agent, vpc.publicAdmin)"
  type        = string
}

variable "node_service_account_id" {
  description = "SA нод (container-registry.images.puller)"
  type        = string
}

variable "k8s_version" {
  description = "Версия Kubernetes"
  type        = string
  default     = "1.34"
}

variable "cluster_ipv4_range" {
  description = "CIDR подов (не должен пересекаться с подсетями VPC)"
  type        = string
  default     = "10.112.0.0/16"
}

variable "service_ipv4_range" {
  description = "CIDR сервисов (не должен пересекаться с подсетями VPC)"
  type        = string
  default     = "10.96.0.0/16"
}

variable "master_allowed_cidrs" {
  description = "Откуда разрешён доступ к API мастера (443/6443). GitHub-раннеры без фиксированных IP, поэтому по умолчанию — отовсюду"
  type        = list(string)
  default     = ["0.0.0.0/0"]
}

variable "nodeport_allowed_cidrs" {
  description = "Откуда разрешён доступ к NodePort (30000-32767) — по умолчанию только из VPC (ALB)"
  type        = list(string)
  default     = ["10.0.0.0/16"]
}

variable "node_count" {
  description = "Количество нод (распределяются по зонам из node_subnets)"
  type        = number
  default     = 2
}

variable "node_platform_id" {
  type    = string
  default = "standard-v3"
}

variable "node_cores" {
  type    = number
  default = 2
}

variable "node_memory" {
  description = "ГБ"
  type        = number
  default     = 4
}

variable "node_core_fraction" {
  description = "Гарантированная доля vCPU, %"
  type        = number
  default     = 50
}

variable "node_disk_size" {
  description = "ГБ"
  type        = number
  default     = 64
}

variable "node_preemptible" {
  description = "Прерываемые ВМ (дешевле, для dev)"
  type        = bool
  default     = false
}

variable "node_max_expansion" {
  description = "Сколько нод можно создать сверх node_count при обновлении"
  type        = number
  default     = 0
}

variable "node_max_unavailable" {
  description = "Сколько нод можно одновременно вывести при обновлении"
  type        = number
  default     = 1
}
