output "function_id" {
  description = "ID функции модерации"
  value       = yandex_function.moderation.id
}

output "trigger_id" {
  description = "ID триггера Object Storage"
  value       = yandex_function_trigger.moderation.id
}
