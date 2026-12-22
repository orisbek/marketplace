#!/usr/bin/env bash
# Локальный стенд marketplace в kind: кластер, PostgreSQL (primary+replica), MinIO, 3 сервиса.
# Идемпотентно: повторный запуск пересобирает образы и перекатывает сервисы.
# Нужны: docker, kind, kubectl, openssl. Запуск из любого каталога: bash devops/local/up.sh
set -euo pipefail
export MSYS_NO_PATHCONV=1 # Git Bash на Windows: не трогать аргументы вида //host

CLUSTER=mp-local
CTX="kind-$CLUSTER"
NS=marketplace
SERVICES="catalog orders reviews"
CNPG_VERSION=1.31.0
METRICS_SERVER_VERSION=v0.9.2

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"

# Всегда явный контекст: в kubeconfig рядом лежат облачные кластеры
k() { kubectl --context "$CTX" "$@"; }
step() { printf '\n==> %s\n' "$*"; }
rand() { openssl rand -hex "$1"; }

step "Кластер kind ($CLUSTER)"
if kind get clusters 2>/dev/null | grep -qx "$CLUSTER"; then
  echo "уже есть"
else
  kind create cluster --config devops/local/kind-config.yaml --wait 180s
fi

step "metrics-server (нужен HPA)"
k apply -f "https://github.com/kubernetes-sigs/metrics-server/releases/download/$METRICS_SERVER_VERSION/components.yaml"
# kubelet в kind с самоподписанным сертификатом
k -n kube-system get deploy metrics-server -o jsonpath='{.spec.template.spec.containers[0].args}' | grep -q kubelet-insecure-tls \
  || k -n kube-system patch deploy metrics-server --type=json \
    -p '[{"op":"add","path":"/spec/template/spec/containers/0/args/-","value":"--kubelet-insecure-tls"}]'

step "Оператор CloudNativePG $CNPG_VERSION"
k apply --server-side --force-conflicts \
  -f "https://raw.githubusercontent.com/cloudnative-pg/cloudnative-pg/release-${CNPG_VERSION%.*}/releases/cnpg-$CNPG_VERSION.yaml"
k -n cnpg-system rollout status deploy/cnpg-controller-manager --timeout=180s

step "Namespace и секреты MinIO"
k apply -f devops/k8s/namespace.yaml
if ! k -n "$NS" get secret minio-creds >/dev/null 2>&1; then
  k -n "$NS" create secret generic minio-creds \
    --from-literal=ROOT_USER=admin \
    --from-literal=ROOT_PASSWORD="$(rand 16)" \
    --from-literal=UPLOADER_KEY=uploader \
    --from-literal=UPLOADER_SECRET="$(rand 16)" \
    --from-literal=MODERATION_KEY=moderation \
    --from-literal=MODERATION_SECRET="$(rand 16)" \
    --from-literal=WEBHOOK_TOKEN="$(rand 32)"
fi
# Стенд, поднятый до появления модерации: дописываем токен webhook
if [ -z "$(k -n "$NS" get secret minio-creds -o jsonpath='{.data.WEBHOOK_TOKEN}')" ]; then
  k -n "$NS" patch secret minio-creds -p "{\"stringData\":{\"WEBHOOK_TOKEN\":\"$(rand 32)\"}}"
fi

step "PostgreSQL и MinIO"
k apply -f devops/local/postgres.yaml
k -n "$NS" delete job minio-setup --ignore-not-found >/dev/null
k apply -f devops/local/minio.yaml

step "Сборка образов и загрузка в kind"
for s in $SERVICES; do
  docker build -q -t "mp/$s:local" "backend/services/$s"
  kind load docker-image --name "$CLUSTER" "mp/$s:local"
done
docker build -q -t mp/moderation:local \
  -f backend/functions/moderation/local/Dockerfile backend/functions/moderation
kind load docker-image --name "$CLUSTER" mp/moderation:local

step "Ожидание PostgreSQL (primary + replica)"
# Ресурс Cluster появляется сразу, condition Ready — когда оба инстанса подняты
k -n "$NS" wait cluster/mp-pg --for=condition=Ready --timeout=600s

step "Секреты сервисов"
secret_val() { k -n "$NS" get secret "$1" -o "jsonpath={.data.$2}" | base64 -d; }
DB_PASSWORD="$(secret_val mp-pg-app password)"
INTERNAL_TOKEN="$(secret_val marketplace-secrets INTERNAL_TOKEN 2>/dev/null || true)"
INTERNAL_TOKEN="${INTERNAL_TOKEN:-$(rand 32)}"
k -n "$NS" create secret generic marketplace-secrets \
  --from-literal=DATABASE_URL="postgresql+psycopg://marketplace:$DB_PASSWORD@mp-pg-rw:5432/marketplace" \
  --from-literal=INTERNAL_TOKEN="$INTERNAL_TOKEN" \
  --dry-run=client -o yaml | k apply -f -
k -n "$NS" create secret generic catalog-s3 \
  --from-literal=AWS_ACCESS_KEY_ID="$(secret_val minio-creds UPLOADER_KEY)" \
  --from-literal=AWS_SECRET_ACCESS_KEY="$(secret_val minio-creds UPLOADER_SECRET)" \
  --dry-run=client -o yaml | k apply -f -
k -n "$NS" create secret generic moderation-secrets \
  --from-literal=DATABASE_URL="postgresql+psycopg://marketplace:$DB_PASSWORD@mp-pg-rw:5432/marketplace" \
  --from-literal=AWS_ACCESS_KEY_ID="$(secret_val minio-creds MODERATION_KEY)" \
  --from-literal=AWS_SECRET_ACCESS_KEY="$(secret_val minio-creds MODERATION_SECRET)" \
  --from-literal=WEBHOOK_TOKEN="$(secret_val minio-creds WEBHOOK_TOKEN)" \
  --dry-run=client -o yaml | k apply -f -

step "Деплой сервисов (overlay local) и модерации"
k apply -k devops/k8s/overlays/local
k apply -f devops/local/moderation.yaml
# Тег образа не меняется (local), поэтому новый образ подхватываем перезапуском.
# MinIO тоже перезапускаем: настройки webhook читаются только при старте.
for s in $SERVICES moderation minio; do k -n "$NS" rollout restart "deploy/$s" >/dev/null; done
for s in $SERVICES moderation minio; do k -n "$NS" rollout status "deploy/$s" --timeout=300s; done
k -n "$NS" wait job/minio-setup --for=condition=Complete --timeout=180s

step "Готово"
k -n "$NS" get pods -o wide
cat <<EOF

  Catalog  http://localhost:8081/docs
  Orders   http://localhost:8082/docs
  Reviews  http://localhost:8083/docs
  MinIO    http://localhost:9001  (логин: admin, пароль:
           kubectl --context $CTX -n $NS get secret minio-creds -o jsonpath={.data.ROOT_PASSWORD} | base64 -d)

  kubectl --context $CTX -n $NS get pods,hpa
  Удалить стенд: bash devops/local/down.sh
EOF
