#!/usr/bin/env bash
# Локальный стенд marketplace в kind: кластер, PostgreSQL (primary+replica), MinIO, 3 сервиса,
# модерация фото, мониторинг (Prometheus, Grafana, Alertmanager, Loki).
# Идемпотентно: повторный запуск пересобирает образы и перекатывает сервисы.
# Нужны: docker, kind, kubectl, helm, openssl. Запуск из любого каталога: bash devops/local/up.sh
# MONITORING=0 bash devops/local/up.sh — без стека мониторинга (экономит ~2 ГБ памяти).
set -euo pipefail
export MSYS_NO_PATHCONV=1 # Git Bash на Windows: не трогать аргументы вида //host

CLUSTER=mp-local
CTX="kind-$CLUSTER"
NS=marketplace
SERVICES="catalog orders reviews"
CNPG_VERSION=1.31.0
METRICS_SERVER_VERSION=v0.9.2
KPS_VERSION=96.9.3   # prometheus-community/kube-prometheus-stack
LOKI_VERSION=7.7.0   # grafana/loki
ALLOY_VERSION=1.17.0 # grafana/alloy
MONITORING="${MONITORING:-1}"

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"

# Всегда явный контекст: в kubeconfig рядом лежат облачные кластеры
k() { kubectl --context "$CTX" "$@"; }
step() { printf '\n==> %s\n' "$*"; }
rand() { openssl rand -hex "$1"; }
# Путь для Windows-программ (docker.exe, kind.exe): MSYS_NO_PATHCONV отключает автоконвертацию
winpath() { if command -v cygpath >/dev/null; then cygpath -w "$1"; else echo "$1"; fi; }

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

step "Кластер kind ($CLUSTER)"
if kind get clusters 2>/dev/null | grep -qx "$CLUSTER"; then
  echo "уже есть"
else
  kind create cluster --config devops/local/kind-config.yaml --wait 180s
  step "Предзагрузка образов в kind"
  for img in "ghcr.io/cloudnative-pg/cloudnative-pg:$CNPG_VERSION" ghcr.io/cloudnative-pg/postgresql:17 \
    ghcr.io/coollabsio/minio:RELEASE.2025-10-15T17-29-55Z; do
    preload "$img"
  done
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

if [ "$MONITORING" = 1 ]; then
  step "Мониторинг: kube-prometheus-stack, Loki, Alloy"
  helm repo add prometheus-community https://prometheus-community.github.io/helm-charts >/dev/null 2>&1 || true
  helm repo add grafana https://grafana.github.io/helm-charts >/dev/null 2>&1 || true
  helm repo update prometheus-community grafana >/dev/null
  k create namespace monitoring --dry-run=client -o yaml | k apply -f -
  if ! k -n monitoring get secret grafana-admin >/dev/null 2>&1; then
    k -n monitoring create secret generic grafana-admin \
      --from-literal=admin-user=admin --from-literal=admin-password="$(rand 12)"
  fi
  H="helm --kube-context $CTX -n monitoring upgrade --install --wait --timeout 15m"
  $H kps prometheus-community/kube-prometheus-stack --version "$KPS_VERSION" \
    -f devops/local/monitoring/kube-prometheus-stack.values.yaml
  $H loki grafana/loki --version "$LOKI_VERSION" -f devops/local/monitoring/loki.values.yaml
  $H alloy grafana/alloy --version "$ALLOY_VERSION" -f devops/local/monitoring/alloy.values.yaml

  # Что собирать, алерты и дашборд (CRD ServiceMonitor/PrometheusRule ставит kube-prometheus-stack)
  k apply -f devops/local/monitoring/scrape.yaml -f devops/local/monitoring/alerts.yaml
  k -n monitoring create configmap marketplace-dashboard \
    --from-file=marketplace.json=devops/local/monitoring/marketplace-dashboard.json \
    --dry-run=client -o yaml \
    | k label --local -f - grafana_dashboard=1 -o yaml \
    | k apply -f -
fi

step "Готово"
k -n "$NS" get pods -o wide
cat <<EOF

  Catalog  http://localhost:8081/docs
  Orders   http://localhost:8082/docs
  Reviews  http://localhost:8083/docs
  MinIO    http://localhost:9001  (логин: admin, пароль:
           kubectl --context $CTX -n $NS get secret minio-creds -o jsonpath={.data.ROOT_PASSWORD} | base64 -d)
EOF
if [ "$MONITORING" = 1 ]; then
  cat <<EOF
  Grafana       http://localhost:3000/d/marketplace  (логин: admin, пароль:
                kubectl --context $CTX -n monitoring get secret grafana-admin -o jsonpath={.data.admin-password} | base64 -d)
  Prometheus    http://localhost:9090/alerts
  Alertmanager  http://localhost:9093
EOF
fi
cat <<EOF

  kubectl --context $CTX -n $NS get pods,hpa
  Удалить стенд: bash devops/local/down.sh
EOF
