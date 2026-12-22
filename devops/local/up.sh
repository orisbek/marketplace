#!/usr/bin/env bash
# Локальный стенд marketplace в kind — бесплатная замена облака.
#   1. Платформа — Terraform (infra/environments/local): кластер, PostgreSQL primary+replica,
#      MinIO, секреты, metrics-server, мониторинг (Prometheus, Grafana, Alertmanager, Loki).
#   2. Приложение — как в CI: сборка образов и kustomize (devops/k8s/overlays/local) + модерация.
# Идемпотентно: повторный запуск применяет изменения Terraform, пересобирает образы и перекатывает сервисы.
# Нужны: docker, kind, kubectl, terraform. Запуск из любого каталога: bash devops/local/up.sh
# MONITORING=0 bash devops/local/up.sh — без стека мониторинга (экономит ~2 ГБ памяти).
set -euo pipefail
export MSYS_NO_PATHCONV=1 # Git Bash на Windows: не трогать аргументы вида //host

CLUSTER=mp-local
CTX="kind-$CLUSTER"
NS=marketplace
SERVICES="catalog orders reviews"
MONITORING="${MONITORING:-1}"

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
TF_DIR="$ROOT/infra/environments/local"
cd "$ROOT"

k() { kubectl --context "$CTX" "$@"; } # всегда явный контекст: рядом облачные кластеры
step() { printf '\n==> %s\n' "$*"; }
# Путь для Windows-программ (docker.exe, kind.exe, terraform.exe): MSYS_NO_PATHCONV отключает автоконвертацию
winpath() { if command -v cygpath >/dev/null; then cygpath -w "$1"; else echo "$1"; fi; }
tf() { terraform -chdir="$(winpath "$TF_DIR")" "$@"; }

# Образы с ghcr.io внутри kind качаются очень медленно: скачиваем на хосте и грузим архивом.
# --platform: иначе kind load падает на мультиархитектурных образах ("content digest not found").
preload() {
  local img="$1" plat tar
  plat="linux/$(docker version -f '{{.Server.Arch}}')"
  docker pull -q --platform "$plat" "$img" >/dev/null
  tar="$(mktemp)"
  if docker save --platform "$plat" -o "$(winpath "$tar")" "$img" \
    && kind load image-archive --name "$CLUSTER" "$(winpath "$tar")" >/dev/null; then
    echo "  $img"
  else
    echo "  $img: не загрузился, кластер скачает его сам"
  fi
  rm -f "$tar"
}

TF_VARS=(-var "cluster_name=$CLUSTER" -var "enable_monitoring=$([ "$MONITORING" = 1 ] && echo true || echo false)")

step "Terraform init"
tf init -input=false >/dev/null

if ! kind get clusters 2>/dev/null | grep -qx "$CLUSTER"; then
  step "Кластер kind (terraform apply -target)"
  # Кластер отдельно и первым: в него нужно предзагрузить образы до создания PostgreSQL/MinIO
  tf apply -input=false -auto-approve "${TF_VARS[@]}" -target=kind_cluster.this
  step "Предзагрузка образов в kind (devops/local/images.txt)"
  grep -vE '^\s*(#|$)' devops/local/images.txt | tr -d '\r' | while read -r img; do
    preload "$img"
  done
fi

step "Платформа: terraform apply"
tf apply -input=false -auto-approve "${TF_VARS[@]}"
# Контекст kind-mp-local в ~/.kube/config (провайдер kind может писать kubeconfig в свой файл)
kind export kubeconfig --name "$CLUSTER" >/dev/null 2>&1

step "Сборка образов и загрузка в kind"
for s in $SERVICES; do
  docker build -q -t "mp/$s:local" "backend/services/$s"
  kind load docker-image --name "$CLUSTER" "mp/$s:local"
done
docker build -q -t mp/moderation:local \
  -f backend/functions/moderation/local/Dockerfile backend/functions/moderation
kind load docker-image --name "$CLUSTER" mp/moderation:local

step "Деплой приложения (overlay local) и модерации"
k apply -k devops/k8s/overlays/local
k apply -f devops/local/moderation.yaml
# Тег образа не меняется (local), поэтому новый образ подхватываем перезапуском
for s in $SERVICES moderation; do k -n "$NS" rollout restart "deploy/$s" >/dev/null; done
for s in $SERVICES moderation; do k -n "$NS" rollout status "deploy/$s" --timeout=300s; done

step "Готово"
k -n "$NS" get pods -o wide
echo
tf output urls
cat <<EOF

  Пароли: terraform -chdir=infra/environments/local output -raw grafana_admin_password
          terraform -chdir=infra/environments/local output -raw minio_root_password   (MinIO, логин admin)
  kubectl --context $CTX -n $NS get pods,hpa
  Удалить стенд: bash devops/local/down.sh
EOF
