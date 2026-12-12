output "service_account_ids" {
  description = "Карта: имя аккаунта -> ID"
  value       = { for k, sa in yandex_iam_service_account.this : k => sa.id }
}
