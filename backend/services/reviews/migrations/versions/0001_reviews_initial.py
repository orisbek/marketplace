"""reviews: начальная схема (отзывы на товары)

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

    op.execute("CREATE SCHEMA IF NOT EXISTS reviews")
    op.execute("CREATE TYPE reviews.review_status AS ENUM ('published', 'hidden')")

    op.execute(
        """
        CREATE TABLE reviews.reviews (
            id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            product_id  uuid     NOT NULL,          -- логическая ссылка на catalog.products
            author_id   uuid     NOT NULL,
            order_id    uuid,                       -- логическая ссылка на orders.orders
            rating      smallint NOT NULL CHECK (rating BETWEEN 1 AND 5),
            text        text     NOT NULL DEFAULT '',
            status      reviews.review_status NOT NULL DEFAULT 'published',
            created_at  timestamptz NOT NULL DEFAULT now(),
            updated_at  timestamptz NOT NULL DEFAULT now(),
            UNIQUE (product_id, author_id)          -- один отзыв от пользователя на товар
        )
        """
    )
    op.execute(
        """
        CREATE INDEX reviews_product_idx ON reviews.reviews (product_id, created_at DESC)
            WHERE status = 'published'
        """
    )
    op.execute(
        """
        CREATE TRIGGER reviews_updated_at BEFORE UPDATE ON reviews.reviews
            FOR EACH ROW EXECUTE FUNCTION public.set_updated_at()
        """
    )


def downgrade() -> None:
    # public.set_updated_at не удаляем: её используют catalog и orders
    op.execute("DROP SCHEMA reviews CASCADE")
