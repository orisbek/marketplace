# Локальный стенд (kind) — бесплатная замена облака

Весь стенд работает в Docker на ноутбуке и повторяет архитектуру из Yandex Cloud.
Манифесты сервисов те же (`devops/k8s/base`), отличается только overlay `devops/k8s/overlays/local`.

| В облаке | Локально |
|---|---|
| Managed Kubernetes, ноды в зонах a и d | kind: control-plane + 2 воркера с метками `topology.kubernetes.io/zone=zone-a/zone-d` |
| Managed PostgreSQL, master + replica, автоматический failover | CloudNativePG: 2 инстанса на разных воркерах, сервис `mp-pg-rw` всегда указывает на primary |
| Object Storage, ACL, lifecycle | MinIO: приватные бакеты `raw-uploads` и `processed-data`, пользователи `uploader` и `moderation` с политиками наименьших привилегий, удаление из raw-uploads через 7 дней |
| Container Registry | `kind load docker-image` |
| ALB | NodePort + проброс портов kind на localhost |
| Cloud Function + триггер Object Storage | Deployment `moderation`: MinIO шлёт webhook на загрузку в `raw-uploads/products/*`, код обработки тот же (`moderation.py`) |
| Vision (moderation) | NudeNet — open-source ONNX-детектор на CPU (`backend/functions/moderation/local`) |

## Требования

Docker Desktop (≥ 4 CPU, 8 ГБ памяти), `kind`, `kubectl`, `openssl`, Git Bash на Windows.

```powershell
winget install Kubernetes.kind
```

## Запуск

```bash
bash devops/local/up.sh     # первый запуск 5–10 минут, повторный пересобирает образы и перекатывает сервисы
bash devops/local/down.sh   # удалить всё
```

| | Адрес |
|---|---|
| Catalog | http://localhost:8081/docs |
| Orders | http://localhost:8082/docs |
| Reviews | http://localhost:8083/docs |
| MinIO S3 API | http://localhost:9000 (на этот адрес подписываются presigned URL) |
| MinIO консоль | http://localhost:9001, логин `admin`, пароль — в Secret `minio-creds` |

Все команды ниже — с явным контекстом, чтобы не задеть облачные кластеры в kubeconfig:

```bash
alias kl='kubectl --context kind-mp-local -n marketplace'
kl get pods -o wide        # поды разнесены по воркерам (зонам)
kl get hpa
kl get cluster mp-pg       # состояние PostgreSQL: primary, число готовых инстансов
```

## Сценарии защиты

**Failover пода сервиса** — Deployment сразу создаёт новый под, Service не шлёт трафик на неготовый:

```bash
kl delete pod -l app.kubernetes.io/name=catalog
kl get pods -w
```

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
