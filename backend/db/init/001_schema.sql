-- Схема БД маркетплейса (PostgreSQL 16).
-- Один кластер, у каждого сервиса своя схема: catalog, orders, reviews.
-- Внешних ключей между схемами нет: сервисы ссылаются друг на друга по id
-- и проверяют существование через REST (CATALOG_URL), чтобы оставаться независимыми.
-- Пользователи (buyer_id, seller_id, author_id) хранятся как UUID без таблицы:
-- отдельного auth-сервиса в проекте нет.

BEGIN;

-- Общая функция для автообновления updated_at
CREATE OR REPLACE FUNCTION public.set_updated_at() RETURNS trigger AS $$
BEGIN
    NEW.updated_at = now();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- =====================================================================
-- CATALOG: товары, категории, фото и результаты модерации (Vision SafeSearch)
-- =====================================================================
CREATE SCHEMA IF NOT EXISTS catalog;

CREATE TYPE catalog.product_status AS ENUM (
    'draft',               -- создан продавцом, фото ещё не загружены
    'pending_moderation',  -- фото на проверке в Cloud Function
    'active',              -- виден покупателям
    'rejected',            -- не прошёл модерацию
    'archived'             -- снят с продажи
);

CREATE TYPE catalog.moderation_status AS ENUM ('pending', 'approved', 'rejected', 'error');

CREATE TABLE catalog.categories (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    parent_id   uuid REFERENCES catalog.categories (id) ON DELETE SET NULL,
    name        varchar(100) NOT NULL,
    slug        varchar(100) NOT NULL UNIQUE,
    created_at  timestamptz  NOT NULL DEFAULT now()
);

CREATE TABLE catalog.products (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    seller_id    uuid           NOT NULL,
    category_id  uuid           REFERENCES catalog.categories (id) ON DELETE SET NULL,
    title        varchar(200)   NOT NULL,
    description  text           NOT NULL DEFAULT '',
    price        numeric(12, 2) NOT NULL CHECK (price >= 0),
    currency     char(3)        NOT NULL DEFAULT 'KZT',
    stock        integer        NOT NULL DEFAULT 0 CHECK (stock >= 0),
    status       catalog.product_status NOT NULL DEFAULT 'draft',
    created_at   timestamptz    NOT NULL DEFAULT now(),
    updated_at   timestamptz    NOT NULL DEFAULT now()
);
CREATE INDEX products_seller_idx   ON catalog.products (seller_id);
CREATE INDEX products_category_idx ON catalog.products (category_id);
CREATE INDEX products_status_idx   ON catalog.products (status);
CREATE TRIGGER products_updated_at BEFORE UPDATE ON catalog.products
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

-- Фото товара. raw_key: объект в бакете raw-uploads (presigned URL на загрузку),
-- processed_key: объект в processed-data после одобрения модерацией.
CREATE TABLE catalog.product_images (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    product_id         uuid NOT NULL REFERENCES catalog.products (id) ON DELETE CASCADE,
    raw_key            varchar(512) NOT NULL UNIQUE,
    processed_key      varchar(512),
    content_type       varchar(100),
    position           smallint NOT NULL DEFAULT 0,
    moderation_status  catalog.moderation_status NOT NULL DEFAULT 'pending',
    created_at         timestamptz NOT NULL DEFAULT now(),
    updated_at         timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX product_images_product_idx ON catalog.product_images (product_id);
CREATE INDEX product_images_pending_idx ON catalog.product_images (moderation_status)
    WHERE moderation_status = 'pending';
CREATE TRIGGER product_images_updated_at BEFORE UPDATE ON catalog.product_images
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

-- Результат вызова Vision API (classifier "moderation"). Пишет Cloud Function.
-- Несколько строк на одно фото, если была повторная проверка.
CREATE TABLE catalog.image_moderations (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    image_id    uuid NOT NULL REFERENCES catalog.product_images (id) ON DELETE CASCADE,
    provider    varchar(50) NOT NULL DEFAULT 'yandex-vision',
    verdict     catalog.moderation_status NOT NULL,
    -- уверенность по классам: adult, gruesome, text, watermarks (0..1)
    scores      jsonb NOT NULL DEFAULT '{}'::jsonb,
    raw_response jsonb,
    error       text,
    checked_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX image_moderations_image_idx ON catalog.image_moderations (image_id, checked_at DESC);

-- =====================================================================
-- ORDERS: заказы и позиции
-- =====================================================================
CREATE SCHEMA IF NOT EXISTS orders;

CREATE TYPE orders.order_status AS ENUM ('created', 'paid', 'shipped', 'delivered', 'cancelled');

CREATE TABLE orders.orders (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    buyer_id      uuid           NOT NULL,
    status        orders.order_status NOT NULL DEFAULT 'created',
    total_amount  numeric(12, 2) NOT NULL DEFAULT 0 CHECK (total_amount >= 0),
    currency      char(3)        NOT NULL DEFAULT 'KZT',
    created_at    timestamptz    NOT NULL DEFAULT now(),
    updated_at    timestamptz    NOT NULL DEFAULT now()
);
CREATE INDEX orders_buyer_idx  ON orders.orders (buyer_id, created_at DESC);
CREATE INDEX orders_status_idx ON orders.orders (status);
CREATE TRIGGER orders_updated_at BEFORE UPDATE ON orders.orders
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

-- product_id ссылается на catalog.products логически (без FK).
-- title и unit_price фиксируются на момент заказа: цена в каталоге может измениться.
CREATE TABLE orders.order_items (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    order_id    uuid           NOT NULL REFERENCES orders.orders (id) ON DELETE CASCADE,
    product_id  uuid           NOT NULL,
    title       varchar(200)   NOT NULL,
    unit_price  numeric(12, 2) NOT NULL CHECK (unit_price >= 0),
    quantity    integer        NOT NULL CHECK (quantity > 0),
    UNIQUE (order_id, product_id)
);
CREATE INDEX order_items_product_idx ON orders.order_items (product_id);

-- История смены статусов (PATCH /orders/{id}/status)
CREATE TABLE orders.order_status_history (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    order_id    uuid NOT NULL REFERENCES orders.orders (id) ON DELETE CASCADE,
    from_status orders.order_status,
    to_status   orders.order_status NOT NULL,
    changed_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX order_status_history_order_idx ON orders.order_status_history (order_id, changed_at);

-- =====================================================================
-- REVIEWS: отзывы на товары
-- =====================================================================
CREATE SCHEMA IF NOT EXISTS reviews;

CREATE TYPE reviews.review_status AS ENUM ('published', 'hidden');

CREATE TABLE reviews.reviews (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    product_id  uuid     NOT NULL,          -- логическая ссылка на catalog.products
    author_id   uuid     NOT NULL,
    order_id    uuid,                       -- логическая ссылка на orders.orders (подтверждённая покупка)
    rating      smallint NOT NULL CHECK (rating BETWEEN 1 AND 5),
    text        text     NOT NULL DEFAULT '',
    status      reviews.review_status NOT NULL DEFAULT 'published',
    created_at  timestamptz NOT NULL DEFAULT now(),
    updated_at  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (product_id, author_id)          -- один отзыв от пользователя на товар
);
CREATE INDEX reviews_product_idx ON reviews.reviews (product_id, created_at DESC)
    WHERE status = 'published';
CREATE TRIGGER reviews_updated_at BEFORE UPDATE ON reviews.reviews
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

COMMIT;
