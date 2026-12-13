output "raw_bucket" {
  description = "Бакет raw-uploads"
  value       = yandex_storage_bucket.raw.bucket
}

output "processed_bucket" {
  description = "Бакет processed-data"
  value       = yandex_storage_bucket.processed.bucket
}

output "uploader_access_key" {
  description = "AWS_ACCESS_KEY_ID для catalog"
  value       = yandex_iam_service_account_static_access_key.uploader.access_key
}

output "uploader_secret_key" {
  description = "AWS_SECRET_ACCESS_KEY для catalog"
  value       = yandex_iam_service_account_static_access_key.uploader.secret_key
  sensitive   = true
}
