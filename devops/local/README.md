# Локальный стенд (kind) — бесплатная замена облака

Весь стенд работает в Docker на ноутбуке и повторяет архитектуру из Yandex Cloud.
Как и в облаке, платформу описывает **Terraform** (`infra/environments/local`), а приложение деплоится kustomize:
манифесты сервисов те же (`devops/k8s/base`), отличается только overlay `devops/k8s/overlays/local`.

| В облаке | Локально |
|---|---|
| Managed Kubernetes, ноды в зонах a и d | kind: control-plane + 2 воркера с метками `topology.kubernetes.io/zone=zone-a/zone-d` |
| Managed PostgreSQL, master + replica, автоматический failover | CloudNativePG: 2 инстанса на разных воркерах, сервис `mp-pg-rw` всегда указывает на primary |
| Object Storage, ACL, lifecycle | MinIO: приватные бакеты `raw-uploads` и `processed-data`, пользователи `uploader` и `moderation` с политиками наименьших привилегий, удаление из raw-uploads через 7 дней |
| Container Registry | `kind load docker-image` |
| ALB | NodePort + проброс портов kind на localhost |
| Cloud Function + триггер Object Storage | Deployment `moderation`: MinIO шлёт webhook на загрузку в `raw-uploads/products/*`, код обработки тот же (`moderation.py`) |
| Vision (moderation) | NudeNet — open-source ONNX-детектор на CPU (`backend/functions/moderation/local`) |
| Yandex Monitoring + алерты | Prometheus + Grafana + Alertmanager (kube-prometheus-stack), метрики сервисов `/metrics`, PostgreSQL — экспортер CloudNativePG |
| Cloud Logging | Loki + Grafana Alloy, метка `level` из JSON-логов |

## Требования

Docker Desktop (≥ 4 CPU, 8 ГБ памяти; с мониторингом — 10 ГБ), `terraform`, `kind`, `kubectl`, Git Bash на Windows.
Без мониторинга: `MONITORING=0 bash devops/local/up.sh`.

```powershell
winget install Kubernetes.kind
```

## Запуск

```bash
bash devops/local/up.sh     # первый запуск 15–25 минут (скачивание образов), повторный — ~5 минут
bash devops/local/down.sh   # удалить всё
```

| | Адрес |
|---|---|
| Catalog | http://localhost:8081/docs |
| Orders | http://localhost:8082/docs |
| Reviews | http://localhost:8083/docs |
| MinIO S3 API | http://localhost:9000 (на этот адрес подписываются presigned URL) |
| MinIO консоль | http://localhost:9001, логин `admin`, пароль: `terraform -chdir=infra/environments/local output -raw minio_root_password` |
| Grafana | http://localhost:3000/d/marketplace, логин `admin`, пароль: `terraform -chdir=infra/environments/local output -raw grafana_admin_password` |
| Prometheus | http://localhost:9090 (алерты: /alerts) |
| Alertmanager | http://localhost:9093 |

Все команды ниже — с явным контекстом, чтобы не задеть облачные кластеры в kubeconfig:

```bash
alias kl='kubectl --context kind-mp-local -n marketplace'
kl get pods -o wide        # поды разнесены по воркерам (зонам)
kl get hpa
kl get cluster mp-pg       # состояние PostgreSQL: primary, число готовых инстансов
```

## Terraform (`infra/environments/local`)

| Файл | Что описывает | Аналог в облаке |
|---|---|---|
| `cluster.tf` | kind: control-plane + 2 воркера с зонами, порты на localhost | `modules/k8s` |
| `platform.tf` | metrics-server, оператор CloudNativePG, namespace | — |
| `data.tf` | PostgreSQL primary+replica, MinIO + Job настройки бакетов, пароли (`random_password`), секреты приложения | `modules/db`, `modules/storage` |
| `monitoring.tf` | kube-prometheus-stack, Loki, Alloy, ServiceMonitor/PodMonitor, алерты, дашборд | `modules/monitoring` |

`up.sh` = `terraform apply` + сборка образов + `kubectl apply -k`. Образы из `images.txt` перед этим скачиваются
на хосте и загружаются в kind: изнутри kind внешние registry отвечают очень медленно.

```bash
cd infra/environments/local
terraform plan                          # на поднятом стенде: No changes
terraform plan -var db_instances=1      # демо: diff "instances: 2 -> 1" у PostgreSQL
terraform apply -var db_instances=1     # применить: оператор удалит реплику
terraform apply                         # вернуть 2 инстанса
terraform output urls
terraform destroy                       # удалить стенд ресурс за ресурсом (быстрее: devops/local/down.sh)
```

## Сценарии защиты

**Failover пода сервиса** — Deployment сразу создаёт новый под, Service не шлёт трафик на неготовый:

```bash
kl delete pod -l app.kubernetes.io/name=catalog
kl get pods -w
```

**Нагрузочный тест + HPA** (`devops/load-tests/load.js`, k6: `winget install GrafanaLabs.k6`):

```bash
kl get hpa -w                          # в отдельном окне
k6 run devops/load-tests/load.js       # 30 с разогрев, 2 мин рост до 40 VU, 3 мин пик, 30 с спад
```

Покупатели листают каталог: список товаров, карточка, категории, отзывы, рейтинг, свои заказы.
CPU catalog и reviews поднимается выше 60 % от requests — HPA добавляет поды (локально до 3, в prod до 5).
На дашборде видно рост RPS, панели «Реплики» и «CPU подов относительно requests».
Пороги k6: ошибок < 1 %, p95 < 1 с — тест проверяет, что масштабирование проходит без ошибок.
Через ~5 минут после теста HPA возвращает поды к минимуму (`stabilizationWindowSeconds: 300`).

**Failover мастера БД** — оператор промоутит реплику, `mp-pg-rw` переключается на новый primary:

```bash
kl get cluster mp-pg -o jsonpath='{.status.currentPrimary}{"\n"}'   # например mp-pg-1
kl delete pod mp-pg-1
kl get cluster mp-pg -w                                             # currentPrimary -> mp-pg-2
curl http://localhost:8081/products                                 # данные на месте
```

## Модерация фото

```
клиент --PUT по presigned URL--> MinIO raw-uploads/products/...
MinIO --webhook (очередь, повторы)--> moderation:8080/events
moderation: скачать фото -> NudeNet -> решение -> запись в БД, копия в processed-data
```

- Логика та же, что у облачной функции: `process_object` из `backend/functions/moderation/moderation.py`.
  Отличаются только источник события (webhook MinIO вместо триггера) и классификатор.
- **NudeNet** вместо Vision: оценка `adult` = максимальная уверенность среди откровенных меток
  (`*_EXPOSED`), порог `ADULT_THRESHOLD=0.5`. Насилие (`gruesome`) NudeNet не определяет.
- Файл, который не декодируется как картинка, отклоняется сразу с причиной в `image_moderations.error`.
- Пока модерация недоступна или отвечает 5xx, MinIO копит события в очереди и досылает их после восстановления.

Проверка:

```bash
kl logs deploy/moderation -f      # JSON-логи: verdict, scores, product_status
# товар -> POST /products/{id}/upload-url -> PUT файла -> POST /products/{id}/publish
# через 1–2 с: GET /products/{id}/images/{image_id} -> approved / rejected
```

## Мониторинг и логи

Файлы: `devops/local/monitoring/`.

- **Метрики сервисов.** catalog, orders и reviews отдают `/metrics` (`http_requests_total` по маршруту и коду,
  `http_request_duration_seconds`). Наружу через Ingress `/metrics` не публикуется. Сбор — `scrape.yaml`.
- **Метрики БД** — экспортер CloudNativePG: транзакции, соединения, отставание реплики, число живых инстансов.
- **Дашборд `Marketplace`** (`marketplace-dashboard.json`): CPU/RAM узлов, RPS, 5xx, p95, реплики HPA и CPU подов
  относительно requests, PostgreSQL, ошибки из логов.
- **Алерты** (`alerts.yaml`):

  | Алерт | Условие |
  |---|---|
  | `NodeHighCPU` | CPU узла > 80 % дольше 3 минут |
  | `HighHttp5xxRate` | доля 5xx у сервиса > 5 % дольше 2 минут |
  | `PostgresInstanceDown` | живых инстансов PostgreSQL меньше 2 дольше 1 минуты |
  | `HPAAtMaxReplicas` | HPA на максимуме реплик дольше 5 минут |

- **Логи.** Alloy читает логи подов namespace `marketplace` и отправляет в Loki, поле `level` из JSON становится меткой.
  В Grafana → Explore → Loki:

  ```
  {namespace="marketplace", level="ERROR"}                 # все ошибки
  {namespace="marketplace", app="catalog"} | json | status >= 500
  {namespace="marketplace", app="moderation"} | json | verdict="rejected"
  ```

**Демо алерта (проверено, ~3 минуты):** остановить catalog — orders не сможет зарезервировать товар и ответит 503.

```bash
kl scale deploy/catalog --replicas=0
# в другом окне слать заказы, например k6 или в цикле:
#   curl -X POST localhost:8082/orders -H "X-User-Id: <uuid>" -H 'Content-Type: application/json' \
#        -d '{"items":[{"product_id":"<id>","quantity":1}]}'
```

На дашборде растут «Ошибки HTTP 5xx» и «Ошибки в логах», в Loki видны строки `upstream call failed`.
`HighHttp5xxRate` через ~1 минуту переходит в `pending`, ещё через 2 — в `firing` и появляется в Alertmanager.
Вернуть: `kl scale deploy/catalog --replicas=1`.

`PostgresInstanceDown` при `kl delete pod <primary>` обычно не успевает сработать: CloudNativePG пересоздаёт под
быстрее, чем за минуту (`for: 1m`). Сам failover виден на панели «Инстансы PostgreSQL».
