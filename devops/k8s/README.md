# Манифесты Kubernetes (Роль 3)

```
devops/k8s/
  namespace.yaml          namespace marketplace (применяется один раз вручную)
  secret.example.yaml     шаблоны Secret без значений
  base/                   общее для всех окружений
    common-config.yaml    ConfigMap: LOG_LEVEL, пулы БД, адреса соседей
    catalog|orders|reviews/  Deployment, Service, ConfigMap, HPA
  overlays/dev            registry dev, бакет dev, HPA 1–3
  overlays/prod           registry prod, бакет prod, HPA 2–5, PodDisruptionBudget
```

Для каждого сервиса:
- **Deployment** — RollingUpdate (`maxSurge: 1`, `maxUnavailable: 0`), requests 100m / 192Mi, limits 500m / 384Mi,
  запуск от UID 10001, read-only rootfs, реплики разносятся по зонам a и d.
- **Пробы:** `startupProbe` на `/health` (до 150 с на миграции при старте), `livenessProbe` на `/health`,
  `readinessProbe` на `/ready` (проверяет БД: при недоступной БД под выводится из балансировки, но не перезапускается).
- **Service** — ClusterIP, порт 8000. Сервисы ходят друг к другу по `http://<svc>:8000`.
- **HPA** — по CPU 70 %. `replicas` в Deployment не задан, чтобы `kubectl apply` не сбрасывал число реплик.
- Миграции Alembic выполняет сам контейнер при старте (`RUN_MIGRATIONS=true`, под advisory lock).
  Схему `catalog.*`, в том числе `product_images`, создаёт catalog: функция модерации начнёт работать после его первого деплоя.

## Первичная настройка кластера (один раз на окружение, администратор)

У SA CI роль `k8s.cluster-api.editor`, создать namespace он не может, Secret в CI тоже не передаются.
Поэтому namespace и Secret создаются вручную:

```bash
yc managed-kubernetes cluster get-credentials mp-k8s-dev --external   # prod: mp-k8s-prod
kubectl apply -f devops/k8s/namespace.yaml

cd infra/environments/dev    # креды: . .\infra\scripts\tf-env.ps1
DB_URL="postgresql+psycopg://marketplace:$(terraform output -raw db_password)@$(terraform output -raw db_host):6432/marketplace?sslmode=require"
kubectl -n marketplace create secret generic marketplace-secrets \
  --from-literal=DATABASE_URL="$DB_URL" \
  --from-literal=INTERNAL_TOKEN="$(openssl rand -hex 32)"
kubectl -n marketplace create secret generic catalog-s3 \
  --from-literal=AWS_ACCESS_KEY_ID="$(terraform output -raw uploader_access_key)" \
  --from-literal=AWS_SECRET_ACCESS_KEY="$(terraform output -raw uploader_secret_key)"
```

Сменить значение Secret: тот же `create secret ... --dry-run=client -o yaml | kubectl apply -f -`,
затем `kubectl -n marketplace rollout restart deployment`.

## Деплой из CI (`.github/workflows/ci.yml`)

| Событие | Окружение | Что происходит |
|---|---|---|
| PR | — | тесты, линтеры, `kustomize build` + kubeconform для dev и prod |
| push в `main` | dev | + сборка образов, push `cr.yandex/<registry>/<svc>:<git sha>`, деплой |
| тег `v*` | prod | то же самое в prod |

Деплой: `kustomize edit set image` → `kubectl apply` → `kubectl rollout status` (5 мин на сервис).
Если rollout не прошёл — `kubectl rollout undo` для всех трёх сервисов. Деплои в одно окружение идут по очереди.

Настройки в GitHub → Settings → Environments (`dev` и `prod`, для `prod` можно включить Required reviewers):

| Имя | Тип | Значение |
|---|---|---|
| `YC_SA_KEY` | secret | `yc iam key create --service-account-name mp-ci-<env> -o key.json`, содержимое файла |
| `YC_REGISTRY_ID` | variable | dev `crp1qasoecq9g3dsjtoh`, prod `crpddur3f34iindjpq4q` |
| `YC_K8S_ENDPOINT` | variable | dev `https://84.201.157.106`, prod `https://51.250.10.137` |
| `YC_K8S_CA` | variable | `yc managed-kubernetes cluster get mp-k8s-<env> --format json \| jq -r .master.master_auth.cluster_ca_certificate` |

Kubeconfig в CI собирается из этих переменных и IAM-токена SA, поэтому `mp-ci-<env>` хватает ролей
`container-registry.images.pusher` и `k8s.cluster-api.editor`.

## Ручной деплой / проверка

```bash
kubectl kustomize devops/k8s/overlays/dev                     # посмотреть итоговые манифесты
kubectl -n marketplace set image deployment/catalog catalog=cr.yandex/crp1qasoecq9g3dsjtoh/catalog:<sha>
kubectl -n marketplace rollout undo deployment/catalog          # откат
kubectl -n marketplace port-forward svc/catalog 8001:8000       # http://localhost:8001/docs
```

Внешнего входа пока нет: ALB (`infra/modules/alb`) ещё не описан. Когда появится — Service переводится в NodePort
(SG нод уже пропускает 30000–32767 из VPC) или ставится ALB Ingress Controller.
