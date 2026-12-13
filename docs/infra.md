# Инфраструктура: ID ресурсов

Ресурсы созданы Terraform-ом (`infra/environments/{dev,prod}`), state хранится в бакете `mp-tfstate-orisbek-2026`.
Актуальные значения всегда можно получить командой `terraform output` в каталоге окружения
(креды: `. .\infra\scripts\tf-env.ps1`).

- Cloud ID: `b1gi5rg3i3p0a6qgg4o1`
- Folder ID: `b1gjsp8t95jd8v4ikq2f` (dev и prod в одном каталоге, ресурсы различаются суффиксом `-dev` / `-prod`)
- Зона по умолчанию: `ru-central1-a`

## Сеть

| Ресурс | dev | prod |
|---|---|---|
| Сеть (`mp-vpc-<env>`) | `enp5m8pbi7eftao8q54b` | `enp1ihvv6clskuuv57ar` |
| public-a — 10.0.1.0/24, ru-central1-a | `e9bct3dn9vae2is4i47q` | `e9b91m1g1mgi5a1c6oa0` |
| public-b — 10.0.2.0/24, ru-central1-b | `e2l221u9a35bc4t56l1a` | `e2li3tfelbmmndd4bpoi` |
| private-a — 10.0.11.0/24, ru-central1-a | `e9bdkdtn4rvaafk62nud` | `e9buqubmor3n2ehv02aa` |
| private-b — 10.0.12.0/24, ru-central1-b | `e2l89e6e0i8qht5ck2q1` | `e2l5m07m0a901cjg9o7j` |
| private-d — 10.0.13.0/24, ru-central1-d | `fl8dc5knb0ornpb52ru9` | `fl86sms1jhj54nk88tk6` |

Public-подсети — для балансировщиков. Private-подсети — для нод k8s, БД и функций, выход в интернет через NAT-шлюз `mp-nat-<env>`.

Ноды k8s и хосты PostgreSQL размещаются в `private-a` и `private-d`: зона `ru-central1-b` недоступна
для Managed PostgreSQL (классы хостов есть только в зонах a/d/e/f), поэтому вторая зона — `d`.

## Container Registry

| | dev | prod |
|---|---|---|
| Registry ID | `crp1qasoecq9g3dsjtoh` | `crpddur3f34iindjpq4q` |
| Адрес | `cr.yandex/crp1qasoecq9g3dsjtoh` | `cr.yandex/crpddur3f34iindjpq4q` |

Пуш образа локально:

```bash
yc container registry configure-docker
docker tag catalog:latest cr.yandex/crp1qasoecq9g3dsjtoh/catalog:<tag>
docker push cr.yandex/crp1qasoecq9g3dsjtoh/catalog:<tag>
```

## Kubernetes (`modules/k8s`)

| | dev | prod |
|---|---|---|
| Кластер (`mp-k8s-<env>`) | `cat706f3ho0h33vg08bq` | `cat4utl0jrbbnarijea4` |
| Группа нод (`mp-ng-<env>`) | `cat2ot9o7v2ek0s4qn0o` | `cats5ie5vbkjqkak0bio` |
| Адрес API | `https://84.201.157.106` | `https://51.250.10.137` |
| Ноды | 2 × 2 vCPU / 4 ГБ, 50%, прерываемые | 3 × 2 vCPU / 6 ГБ, 100% |

- Мастер зональный, `ru-central1-a` (подсеть `private-a`), версия 1.34, канал STABLE, автообновление в окне 01:00–04:00 UTC.
- Публичный IP есть только у мастера (для kubectl и CI). У нод публичных IP нет, выход в интернет через NAT.
- Обновление нод без дополнительной ноды (`max_expansion = 0`, `max_unavailable = 1`): квоты заняты почти полностью,
  поэтому во время обновления одна нода временно недоступна.
- CIDR подов `10.112.0.0/16`, сервисов `10.96.0.0/16` (не пересекаются с VPC `10.0.0.0/16`).

Подключение:

```bash
yc managed-kubernetes cluster get-credentials mp-k8s-dev --external
kubectl get nodes
```

## PostgreSQL (`modules/db`)

| | dev | prod |
|---|---|---|
| Кластер (`mp-pg-<env>`) | `c9qt6fsber00qk6lbfnr` | `c9qr1ct3g5ovspft7rqi` |
| Хост для записи | `c-c9qt6fsber00qk6lbfnr.rw.mdb.yandexcloud.net:6432` | `c-c9qr1ct3g5ovspft7rqi.rw.mdb.yandexcloud.net:6432` |
| Класс хостов / диск | `s2.micro`, 10 ГБ SSD | `s3-c2-m8`, 20 ГБ SSD |
| Хранение бэкапов | 7 дней | 14 дней |
| Защита от удаления | нет | да |

- PostgreSQL 17, 2 хоста: `ru-central1-a` и `ru-central1-d`, без публичных IP. При отказе мастера реплика становится мастером автоматически, и адрес `c-<id>.rw...` начинает указывать на неё.
- Автоматический бэкап каждый день в 22:00 UTC (01:00 МСК), обслуживание по воскресеньям в 02:00 UTC.
- База и пользователь — `marketplace`. Пароль генерирует Terraform: `terraform output -raw db_password`.
  Пароль хранится в tfstate открытым текстом (бакет со state закрыт).

## Security Groups

| Группа | Где применяется | Входящий трафик |
|---|---|---|
| `mp-k8s-main-<env>` | мастер и ноды | проверки балансировщика, весь трафик внутри группы, CIDR подов и сервисов, ICMP из `10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`. Исходящий — весь |
| `mp-k8s-master-<env>` | мастер | TCP 443, 6443 — отовсюду (у GitHub-раннеров нет постоянных IP; ограничивается переменной `master_allowed_cidrs`) |
| `mp-k8s-nodes-<env>` | ноды | TCP 30000–32767 (NodePort) только из `10.0.0.0/16` — для ALB |
| `mp-db-<env>` | PostgreSQL | TCP 6432 только из `mp-k8s-main-<env>` (ноды k8s) и из `198.19.0.0/16` (Cloud Functions в сети VPC) |

## Object Storage (`modules/storage`)

| Бакет | dev | prod | Назначение |
|---|---|---|---|
| raw-uploads | `mp-raw-uploads-dev-ae1bff` | `mp-raw-uploads-prod-fda23f` | Фото продавцов, загрузка по presigned PUT от catalog |
| processed-data | `mp-processed-data-dev-ae1bff` | `mp-processed-data-prod-fda23f` | Фото, одобренные модерацией |

- **Доступ.** Оба бакета приватные, анонимный доступ выключен. Права выданы через ACL (`yandex_storage_bucket_grant`):
  - `mp-uploader-<env>`: READ+WRITE на raw-uploads. Object Storage не принимает WRITE без READ;
  - `mp-functions-<env>`: READ на raw-uploads, READ+WRITE на processed-data.
- **Lifecycle:**
  - raw-uploads: объекты удаляются через 7 дней, незавершённые multipart-загрузки — через 1 день;
  - processed-data: через 30 дней объекты переходят в класс COLD.
- **CORS** на raw-uploads: PUT из браузера.
- **Ключ uploader для catalog** (переменные `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` в K8s Secret): `terraform output uploader_access_key` и `terraform output -raw uploader_secret_key`.

## Cloud Functions (`modules/functions`)

| | dev | prod |
|---|---|---|
| Функция `mp-moderation-<env>` | `d4ev0nta64ui94h1a08k` | `d4engg6ecbtbqs83ta1t` |
| Триггер `mp-moderation-<env>` | `a1sb6act78o2gsv50akp` | `a1su3elpv0espqvtr6qc` |

- **Функция:** Python 3.12, точка входа `index.handler`, 256 МБ, таймаут 60 с. Код собирается в zip из `backend/functions/moderation` без тестов.
- **Сеть.** Функция подключена к VPC и получает адреса из `198.19.0.0/16`, БД видит по приватному адресу. Доступ в интернет (Vision, Object Storage) у неё сохраняется.
- **Триггер:** создание объекта в raw-uploads с префиксом `products/`, по одному событию. При ошибке 3 повтора с интервалом 10 с.
- **Переменные окружения** функции задаёт Terraform: `DATABASE_URL`, `S3_PROCESSED_BUCKET`, ключ Object Storage, пороги модерации.

## Сервисные аккаунты

| Аккаунт | Роли | dev | prod |
|---|---|---|---|
| `mp-k8s-cluster-<env>` | k8s.clusters.agent, vpc.publicAdmin | `aje48j9n7n01f9prpp8k` | `ajelrv7hjlkplbfgb665` |
| `mp-k8s-nodes-<env>` | container-registry.images.puller | `ajeu776ndsehkanmj0fn` | `ajelniem5p8egc5r7tbm` |
| `mp-functions-<env>` | ai.vision.user, storage.editor, vpc.user | `ajeqa5h84u6s8gde7mrn` | `aje2ddkk3vutqh2k2urn` |
| `mp-ci-<env>` | container-registry.images.pusher, k8s.cluster-api.editor | `aje3a7np4mv1lql44829` | `ajekc58afm2bc478a5t3` |

| `mp-uploader-<env>` | ролей на каталог нет, запись в raw-uploads через ACL бакета | `aje1clc2ulhnb7h6r2bp` | `ajenk863vj0a19pq5ge6` |
| `mp-triggers-<env>` | functions.functionInvoker | `aje8u0brgedd27prqh7a` | `aje7m4b0cskg00141575` |

`sa-terraform` (`ajeaegsf8irm1agl614n`) создан вручную в `infra/bootstrap` и используется только для Terraform.

## Статус (2026-12-13)

- `terraform plan` для dev — без изменений, инфраструктура соответствует коду.
- Registry dev проверен: тестовый образ успешно запушен и скачан (затем удалён).
- Пуш из CI под `mp-ci-dev` ещё не проверялся — для этого нужен ключ SA в секретах GitHub.
- Добавлены модули `k8s` и `db`, подсеть `private-d`. Dev применён: 2 ноды `READY` (зоны a и d, без публичных IP),
  PostgreSQL — мастер в a, реплика в d, оба `ALIVE`.
- Prod применён: 3 ноды `READY` (2 в зоне a, 1 в d, без публичных IP), PostgreSQL — мастер в a, реплика в d, оба `ALIVE`.
- `terraform plan` для dev и prod — без изменений.
- Добавлены Object Storage и функция модерации, применены в dev и prod. Проверено:
  - presigned PUT ключом uploader загружает файл в raw-uploads (dev);
  - функция подключается к БД по приватной сети (SG и `198.19.0.0/16` работают) — в dev и prod.

  Функция отвечает ошибкой «relation catalog.product_images does not exist», потому что таблицы создаёт catalog при старте, а в k8s он ещё не развёрнут.
  После apply `terraform plan` для dev и prod — без изменений.
- Квоты облака увеличены заявкой `atdsmka3p84607nj17p5` (обращение VO068428): `mdb.cpu.count` 8, `mdb.memory.size` 32 ГБ,
  HDD 256 ГБ и 8 vCPU в зонах a и d. Квота `compute.instanceMemory.size` (32 ГБ в зонах a и d) ещё на рассмотрении,
  поэтому ноды prod по 6 ГБ: память ВМ в зоне a занята полностью (16 из 16 ГБ). Если квоту одобрят — можно вернуть 8 ГБ.
- Заявка `atdct5th0ndiaid5gqdt` (обращение NM165073): `vpc.subnets.count` 20 (каждый кластер k8s занимает 2 скрытые
  подсети под CIDR подов и сервисов), `vpc.securityGroups.count` 20.
- Почти исчерпаны: `mdb.cpu.count` 8/8, `mdb.memory.size` 32/32 ГБ, память ВМ в зоне a 16/16 ГБ. Для добавления нод
  или повышения класса хостов БД нужна новая заявка на квоты.
