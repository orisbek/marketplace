# API-контракты

Три сервиса на FastAPI. Полная схема с моделями: `GET /docs` (Swagger) у каждого сервиса.

## Общие правила

- **Пользователь** передаётся заголовком `X-User-Id: <uuid>`. Отдельного auth-сервиса в проекте нет. Без заголовка эндпоинты, которым нужен пользователь, отвечают `401`.
- **Ошибки** приходят в виде `{"detail": "текст"}`. Коды: `401` (нет пользователя), `403` (чужой ресурс), `404`, `409` (конфликт состояния: нет остатка, недопустимый переход статуса, дубль), `422` (валидация), `503` (соседний сервис недоступен), `502` (сосед ответил ошибкой).
- **Списки** возвращаются в виде `{"items": [...], "total": N, "limit": 20, "offset": 0}`. Параметры `limit` от 1 до 100 и `offset`.
- **Деньги** передаются строкой с двумя знаками после точки (`"24990.00"`), валюта — ISO-кодом (`KZT`).
- **Трассировка.** Заголовок `X-Request-ID` принимается или генерируется, возвращается в ответе и передаётся в вызовы соседних сервисов. В JSON-логах он записывается в поле `request_id`.
- **`/health`** (liveness, без БД) и **`/ready`** (readiness, проверяет соединение с БД, иначе `503`) есть у всех сервисов.
- **`/internal/*`** используется только для вызовов между сервисами. Нужен заголовок `X-Internal-Token` (переменная `INTERNAL_TOKEN`). **Через ALB/Ingress эти пути наружу не публикуются.**

## Catalog (:8001)

| Метод | Путь | Кто | Описание |
|---|---|---|---|
| GET | `/categories` | все | Список категорий |
| POST | `/categories` | пользователь | `{name, slug, parent_id?}`. Дубль `slug` даёт `409` |
| GET | `/products` | все | Фильтры: `category_id`, `seller_id`, `q` (поиск по названию), `min_price`, `max_price`, `sort` (`new` / `price_asc` / `price_desc`), `status`. Покупатели видят только `active`. Продавец с `seller_id` = своему `X-User-Id` видит все свои статусы |
| GET | `/products/{id}` | все | Товар в статусе `active` или свой в любом статусе. Покупателю показываются только одобренные фото |
| POST | `/products` | продавец | `{title, description, price, currency, stock, category_id?}`. Создаёт товар в статусе `draft` |
| PUT | `/products/{id}` | владелец | Те же поля. Товар из `archived` редактировать нельзя (`409`) |
| DELETE | `/products/{id}` | владелец | Переводит товар в `archived` (мягкое удаление) |
| POST | `/products/{id}/publish` | владелец | Нужно ≥ 1 фото и ни одного отклонённого. Если все фото одобрены, товар становится `active`, иначе `pending_moderation` |
| POST | `/products/{id}/upload-url` | владелец | `{content_type: image/jpeg\|png\|webp}` → `{image_id, raw_key, upload_url, method: "PUT", headers, expires_in}`. Клиент делает PUT по `upload_url`. Не больше 10 фото на товар |
| GET | `/products/{id}/images/{image_id}` | владелец | Статус модерации фото |
| DELETE | `/products/{id}/images/{image_id}` | владелец | Удалить фото. Последнее одобренное фото у товара в статусе `active` удалить нельзя |
| GET | `/internal/products/{id}` | сервисы | Товар в любом статусе (используется reviews) |
| POST | `/internal/stock/reserve` | сервисы | `{items: [{product_id, quantity}]}` → снимок `{title, unit_price, currency, quantity}`. Атомарно: списываются либо все позиции, либо ни одной. `404` — товара нет, `409` — не продаётся или не хватает остатка |
| POST | `/internal/stock/release` | сервисы | Вернуть остатки (отмена заказа или откат) |

Жизненный цикл товара: `draft → (publish) → pending_moderation → active | rejected`, из любого статуса `→ (DELETE) → archived`. Результат модерации фото записывает Cloud Function (см. [db-schema.md](db-schema.md#поток-модерации-фото)).

## Orders (:8002)

| Метод | Путь | Кто | Описание |
|---|---|---|---|
| POST | `/orders` | покупатель | `{items: [{product_id, quantity}]}` (от 1 до 50 позиций). Остатки резервируются в catalog, цена и название фиксируются в заказе, заказ создаётся в статусе `created` |
| GET | `/orders` | покупатель | Свои заказы, новые сверху. Фильтр `status` |
| GET | `/orders/{id}` | покупатель | Свой заказ (чужой даёт `404`) |
| GET | `/orders/{id}/history` | покупатель | История смены статусов |
| PATCH | `/orders/{id}/status` | см. ниже | `{status}` |
| GET | `/internal/orders/{id}` | сервисы | Заказ любого покупателя (используется reviews) |

Статусы: `created → paid | cancelled`, `paid → shipped | cancelled`, `shipped → delivered`. Недопустимый переход даёт `409`. Перевести заказ в `paid` или `cancelled` может только покупатель. При отмене остатки возвращаются в catalog. Если catalog недоступен, заказ не меняется (`503`).

## Reviews (:8003)

| Метод | Путь | Кто | Описание |
|---|---|---|---|
| GET | `/products/{id}/reviews` | все | Опубликованные отзывы, новые сверху |
| GET | `/products/{id}/rating` | все | `{average, count, distribution: {1..5}}` |
| POST | `/products/{id}/reviews` | пользователь | `{rating: 1..5, text?, order_id?}`. Товар должен существовать и продаваться сейчас или раньше (`active`/`archived`, проверка через catalog). Один отзыв на товар от пользователя (`409`). Если указан `order_id`, orders проверяет, что заказ свой, доставлен и содержит этот товар; тогда `verified_purchase: true` |
| DELETE | `/reviews/{id}` | автор | Скрыть отзыв. Новый отзыв этого автора на тот же товар публикует скрытый заново |

## Взаимодействие сервисов (REST)

```
orders  ── POST /internal/stock/reserve, /internal/stock/release ──▶ catalog
reviews ── GET  /internal/products/{id} ───────────────────────────▶ catalog
reviews ── GET  /internal/orders/{id} ─────────────────────────────▶ orders
```

- Таймаут вызова — `HTTP_TIMEOUT` (3 с). Неудачное подключение повторяется 1 раз: это безопасно, потому что запрос до соседа не дошёл.
- **Компенсация при создании заказа.** Если заказ не удалось сохранить после резерва, orders вызывает `release`. Остаётся окно: если ответ на `reserve` потерялся по сети, остаток спишется без заказа. Для учебного проекта это допустимо. Полное решение — резервы с ключом идемпотентности или outbox.

## Переменные окружения

| Имя | Сервисы | Описание |
|---|---|---|
| `DATABASE_URL` | все | `postgresql+psycopg://user:pass@host:port/db`. Для Managed PostgreSQL: порт `6432` и `?sslmode=require` |
| `SERVICE_NAME` | все | Имя сервиса в логах |
| `CATALOG_URL` / `ORDERS_URL` | orders, reviews | Адреса соседних сервисов |
| `INTERNAL_TOKEN` | все | Общий секрет для `/internal/*`. Если пустой, проверка выключена (только для локальной отладки) |
| `RUN_MIGRATIONS` | все | `true` по умолчанию: при старте выполняется `alembic upgrade head` |
| `HTTP_TIMEOUT`, `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `LOG_LEVEL` | все | Тонкая настройка (3 / 5 / 10 / INFO) |
| `S3_RAW_BUCKET`, `S3_ENDPOINT_URL`, `S3_REGION`, `UPLOAD_URL_TTL` | catalog | Бакет `raw-uploads` для presigned URL. Без `S3_RAW_BUCKET` загрузка фото отвечает `503` |
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | catalog | Статический ключ SA с правом записи в `raw-uploads` |
| `SEED_DEMO_DATA` | catalog | Демо-данные. Только для локального запуска |
