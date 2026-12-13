# Схема БД

PostgreSQL 17, один кластер (Managed PostgreSQL, Master + Replica). Каждый сервис владеет своей схемой и не читает чужие таблицы напрямую.

| Схема | Сервис | Таблицы |
|---|---|---|
| `catalog` | catalog | categories, products, product_images, image_moderations |
| `orders` | orders | orders, order_items, order_status_history |
| `reviews` | reviews | reviews |

Межсервисные ссылки (`order_items.product_id`, `reviews.product_id`, `reviews.order_id`) логические, без FK. Сервисы проверяют их через REST (`CATALOG_URL`). Таблицы пользователей нет: `seller_id`, `buyer_id` и `author_id` хранятся как UUID.

## Миграции

DDL хранится в миграциях Alembic, у каждого сервиса свои:

| Сервис | Миграции | Таблица версий |
|---|---|---|
| catalog | `backend/services/catalog/migrations/versions/` | `public.alembic_version_catalog` |
| orders | `backend/services/orders/migrations/versions/` | `public.alembic_version_orders` |
| reviews | `backend/services/reviews/migrations/versions/` | `public.alembic_version_reviews` |

- **Запуск.** Контейнер выполняет `alembic upgrade head` при старте (`RUN_MIGRATIONS=true`), затем запускает uvicorn. Вручную: `alembic upgrade head` в каталоге сервиса с `DATABASE_URL` в окружении.
- **Безопасность параллельного старта.** Все сервисы и реплики берут один advisory lock (`pg_advisory_lock`). Несколько подов, стартующих одновременно, применяют миграции по очереди.
- **Таблицы версий лежат в `public`,** а не в схеме сервиса. Поэтому `downgrade` (`DROP SCHEMA ... CASCADE`) не удаляет историю миграций.
- **Функция `public.set_updated_at()` общая.** Каждая начальная миграция создаёт её через `CREATE OR REPLACE`, а `downgrade` её не удаляет.
- **Новая миграция:** добавьте файл `000N_<описание>.py` в `migrations/versions/` с `down_revision` на предыдущую. Тесты сами проверяют `upgrade → downgrade → upgrade`.

Демо-данные для локального запуска (`SEED_DEMO_DATA=true` у catalog) лежат в `backend/services/catalog/app/seed.py`.

```mermaid
erDiagram
    categories ||--o{ categories : parent
    categories ||--o{ products : contains
    products ||--o{ product_images : has
    product_images ||--o{ image_moderations : checked_by
    orders ||--|{ order_items : contains
    orders ||--o{ order_status_history : logs
    products ||..o{ order_items : "product_id (logical)"
    products ||..o{ reviews : "product_id (logical)"
    orders ||..o{ reviews : "order_id (logical)"

    products {
        uuid id PK
        uuid seller_id
        uuid category_id FK
        varchar title
        numeric price
        int stock
        enum status "draft|pending_moderation|active|rejected|archived"
    }
    product_images {
        uuid id PK
        uuid product_id FK
        varchar raw_key "raw-uploads"
        varchar processed_key "processed-data"
        enum moderation_status "pending|approved|rejected|error"
    }
    image_moderations {
        uuid id PK
        uuid image_id FK
        enum verdict
        jsonb scores "adult, gruesome, text, watermarks"
        jsonb raw_response
    }
    orders {
        uuid id PK
        uuid buyer_id
        enum status "created|paid|shipped|delivered|cancelled"
        numeric total_amount
    }
    order_items {
        uuid id PK
        uuid order_id FK
        uuid product_id
        numeric unit_price "снимок цены"
        int quantity
    }
    reviews {
        uuid id PK
        uuid product_id
        uuid author_id
        smallint rating "1..5"
        enum status "published|hidden"
    }
```

## Поток модерации фото
1. `POST /products/{id}/upload-url`: catalog создаёт строку в `product_images` (`pending`) и выдаёт presigned URL в `raw-uploads/<raw_key>`.
2. Триггер Object Storage запускает Cloud Function `moderation`, она вызывает Vision (classifier `moderation`).
3. Функция пишет результат в `image_moderations` и обновляет `product_images.moderation_status`. При `approved` копирует файл в `processed-data` и заполняет `processed_key`.
4. Если товар ждёт модерации (`pending_moderation`): когда все фото одобрены, он переходит в `active`; если хоть одно отклонено — в `rejected`. Товары в других статусах функция не трогает: `draft` станет `active` при `publish`, если все фото уже одобрены, а новые фото у `active` товара покупателю видны только после одобрения.

Детали функции (`backend/functions/moderation`):

| | |
|---|---|
| Решение | `adult` или `gruesome` ≥ порога (`ADULT_THRESHOLD` / `GRUESOME_THRESHOLD`, по умолчанию 0.5) → `rejected`. `text` и `watermarks` сохраняются в `scores`, но фото не блокируют |
| Повторная доставка события | Уже проверенное фото (`approved` / `rejected`) пропускается, вторая строка в `image_moderations` не появляется |
| Временный сбой (Vision 5xx, сеть, Object Storage) | Функция падает, фото остаётся `pending`, триггер повторяет вызов, после лимита событие уходит в DLQ |
| Неисправимая ошибка (не картинка, тип не jpeg/png/webp, > 10 МБ, Vision 4xx) | Фото `rejected`, текст ошибки в `image_moderations.error`. Продавец удаляет фото и загружает другое |
| Блокировки | Товар, затем фото — тот же порядок, что в catalog, чтобы не было взаимных блокировок с API |
| Доступ | IAM-токен сервисного аккаунта функции для Vision (`ai.vision.user`), статический ключ для Object Storage, `DATABASE_URL` для БД. Функции нужен доступ к сети БД (подключение к VPC и разрешение в SG БД) |

## Локально
`docker compose up --build`: сервисы сами применяют миграции, catalog загружает демо-данные. Начать с чистой БД: `docker compose down -v`.

Если локальный том создан до перехода на миграции (схема из старого `backend/db/init`, PostgreSQL 16), его нужно пересоздать: `docker compose down -v`.
