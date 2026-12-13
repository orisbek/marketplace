"""catalog: начальная схема (товары, категории, фото, модерация)

Revision ID: 0001
Revises:
Create Date: 2026-12-13
"""

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Общая для всех сервисов функция: CREATE OR REPLACE, поэтому миграции
    # catalog, orders и reviews можно применять в любом порядке.
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.set_updated_at() RETURNS trigger AS $$
        BEGIN
            NEW.updated_at = now();
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )

    op.execute("CREATE SCHEMA IF NOT EXISTS catalog")
    op.execute(
        """
        CREATE TYPE catalog.product_status AS ENUM (
            'draft',               -- создан продавцом, фото ещё не загружены
            'pending_moderation',  -- фото на проверке в Cloud Function
            'active',              -- виден покупателям
            'rejected',            -- не прошёл модерацию
            'archived'             -- снят с продажи
        )
        """
    )
    op.execute(
        "CREATE TYPE catalog.moderation_status AS ENUM ('pending', 'approved', 'rejected', 'error')"
    )

    op.execute(
        """
        CREATE TABLE catalog.categories (
            id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            parent_id   uuid REFERENCES catalog.categories (id) ON DELETE SET NULL,
            name        varchar(100) NOT NULL,
            slug        varchar(100) NOT NULL UNIQUE,
            created_at  timestamptz  NOT NULL DEFAULT now()
        )
        """
    )

    op.execute(
        """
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
        )
        """
    )
    op.execute("CREATE INDEX products_seller_idx   ON catalog.products (seller_id)")
    op.execute("CREATE INDEX products_category_idx ON catalog.products (category_id)")
    op.execute("CREATE INDEX products_status_idx   ON catalog.products (status)")
    op.execute(
        """
        CREATE TRIGGER products_updated_at BEFORE UPDATE ON catalog.products
            FOR EACH ROW EXECUTE FUNCTION public.set_updated_at()
        """
    )

    # raw_key: объект в raw-uploads (presigned URL на загрузку),
    # processed_key: объект в processed-data после одобрения модерацией.
    op.execute(
        """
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
        )
        """
    )
    op.execute("CREATE INDEX product_images_product_idx ON catalog.product_images (product_id)")
    op.execute(
        """
        CREATE INDEX product_images_pending_idx ON catalog.product_images (moderation_status)
            WHERE moderation_status = 'pending'
        """
    )
    op.execute(
        """
        CREATE TRIGGER product_images_updated_at BEFORE UPDATE ON catalog.product_images
            FOR EACH ROW EXECUTE FUNCTION public.set_updated_at()
        """
    )

    # Результат Vision API (classifier "moderation"). Пишет Cloud Function.
    op.execute(
        """
        CREATE TABLE catalog.image_moderations (
            id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            image_id     uuid NOT NULL REFERENCES catalog.product_images (id) ON DELETE CASCADE,
            provider     varchar(50) NOT NULL DEFAULT 'yandex-vision',
            verdict      catalog.moderation_status NOT NULL,
            scores       jsonb NOT NULL DEFAULT '{}'::jsonb,
            raw_response jsonb,
            error        text,
            checked_at   timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        """
        CREATE INDEX image_moderations_image_idx
            ON catalog.image_moderations (image_id, checked_at DESC)
        """
    )


def downgrade() -> None:
    # public.set_updated_at не удаляем: её используют orders и reviews
    op.execute("DROP SCHEMA catalog CASCADE")
