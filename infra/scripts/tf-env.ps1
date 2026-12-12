# Загружает креды Yandex Cloud для Terraform в текущую сессию PowerShell.
#
# Использование (обязательно через точку, чтобы переменные остались в сессии):
#   . .\infra\scripts\tf-env.ps1
#   cd infra\environments\dev
#   terraform init
#   terraform apply
#
# Нужны два файла сервисного аккаунта sa-terraform (в git их НЕТ):
#   ~/.yc/sa-terraform-key.json  - авторизованный ключ (для провайдера yandex)
#       yc iam key create --service-account-name sa-terraform --output "$HOME\.yc\sa-terraform-key.json"
#   ~/.yc/sa-terraform-s3.json   - статический ключ (для backend "s3" с tfstate)
#       yc iam access-key create --service-account-name sa-terraform --format json > "$HOME\.yc\sa-terraform-s3.json"

param(
    [string]$KeyFile = "$HOME\.yc\sa-terraform-key.json",
    [string]$S3KeyFile = "$HOME\.yc\sa-terraform-s3.json"
)

foreach ($f in @($KeyFile, $S3KeyFile)) {
    if (-not (Test-Path $f)) {
        Write-Error "Не найден файл $f (как его создать - см. шапку скрипта)"
        return
    }
}

# Провайдер yandex
$env:YC_SERVICE_ACCOUNT_KEY_FILE = (Resolve-Path $KeyFile).Path

# Backend s3 (Object Storage) - ожидает AWS-совместимые переменные
$s3 = Get-Content $S3KeyFile -Raw | ConvertFrom-Json
$env:AWS_ACCESS_KEY_ID = $s3.access_key.key_id
$env:AWS_SECRET_ACCESS_KEY = $s3.secret

Write-Host "Креды Terraform загружены: YC_SERVICE_ACCOUNT_KEY_FILE, AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY"
