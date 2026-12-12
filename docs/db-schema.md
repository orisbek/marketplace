# Схема БД

PostgreSQL 16, один кластер (Managed PostgreSQL, Master + Replica). Каждый сервис владеет своей схемой и не читает чужие таблицы напрямую.

| Схема | Сервис | Таблицы |
|---|---|---|
| `catalog` | catalog | categories, products, product_images, image_moderations |
| `orders` | orders | orders, order_items, order_status_history |
| `reviews` | reviews | reviews |

Межсервисные ссылки (`order_items.product_id`, `reviews.product_id`, `reviews.order_id`) логические, без FK. Сервисы проверяют их через REST (`CATALOG_URL`). Таблицы пользователей нет: `seller_id`, `buyer_id` и `author_id` хранятся как UUID.

DDL: [`backend/db/init/001_schema.sql`](../backend/db/init/001_schema.sql). Тестовые данные для локального запуска: `002_seed.sql`.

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
4. Когда все фото товара одобрены, товар переходит в `active`. Если хоть одно отклонено, товар получает `rejected`.

## Локально
`docker compose up --build` применяет скрипты из `backend/db/init` при первом старте. Чтобы пересоздать схему: `docker compose down -v`.
