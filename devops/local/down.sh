#!/usr/bin/env bash
# Удаляет локальный стенд целиком (кластер kind вместе с данными PostgreSQL и MinIO).
#
# Быстрый путь: удалить кластер и локальный state Terraform — всё, что описано в state, живёт
# внутри кластера. "Правильный" путь для демонстрации IaC (дольше, удаляет ресурс за ресурсом):
#   terraform -chdir=infra/environments/local destroy
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
kind delete cluster --name mp-local
rm -f "$ROOT"/infra/environments/local/terraform.tfstate "$ROOT"/infra/environments/local/terraform.tfstate.backup \
  "$ROOT"/infra/environments/local/mp-local-config
