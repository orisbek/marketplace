output "cluster_id" {
  description = "ID кластера PostgreSQL"
  value       = yandex_mdb_postgresql_cluster.this.id
}

output "host_rw" {
  description = "Особый FQDN, всегда указывающий на текущий мастер"
  value       = "c-${yandex_mdb_postgresql_cluster.this.id}.rw.mdb.yandexcloud.net"
}

output "port" {
  value = 6432
}

output "db_name" {
  value = yandex_mdb_postgresql_database.app.name
}

output "db_user" {
  value = yandex_mdb_postgresql_user.app.name
}

output "db_password" {
  value     = random_password.db.result
  sensitive = true
}
