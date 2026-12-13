output "network_id" {
  description = "ID сети"
  value       = yandex_vpc_network.this.id
}

output "subnet_ids" {
  description = "Карта: имя подсети -> ID"
  value       = { for k, s in yandex_vpc_subnet.this : k => s.id }
}

output "subnet_cidrs" {
  description = "Карта: имя подсети -> CIDR"
  value       = { for k, s in yandex_vpc_subnet.this : k => s.v4_cidr_blocks[0] }
}
