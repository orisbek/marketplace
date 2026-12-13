"""orders: начальная схема (заказы, позиции, история статусов)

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

    op.execute("CREATE SCHEMA IF NOT EXISTS orders")
    op.execute(
        """
        CREATE TYPE orders.order_status AS ENUM
            ('created', 'paid', 'shipped', 'delivered', 'cancelled')
        """
    )

    op.execute(
        """
        CREATE TABLE orders.orders (
            id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            buyer_id      uuid           NOT NULL,
            status        orders.order_status NOT NULL DEFAULT 'created',
            total_amount  numeric(12, 2) NOT NULL DEFAULT 0 CHECK (total_amount >= 0),
            currency      char(3)        NOT NULL DEFAULT 'KZT',
            created_at    timestamptz    NOT NULL DEFAULT now(),
            updated_at    timestamptz    NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX orders_buyer_idx  ON orders.orders (buyer_id, created_at DESC)")
    op.execute("CREATE INDEX orders_status_idx ON orders.orders (status)")
    op.execute(
        """
        CREATE TRIGGER orders_updated_at BEFORE UPDATE ON orders.orders
            FOR EACH ROW EXECUTE FUNCTION public.set_updated_at()
        """
    )

    # product_id ссылается на catalog.products логически (без FK).
    # title и unit_price фиксируются на момент заказа: цена в каталоге может измениться.
    op.execute(
        """
        CREATE TABLE orders.order_items (
            id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            order_id    uuid           NOT NULL REFERENCES orders.orders (id) ON DELETE CASCADE,
            product_id  uuid           NOT NULL,
            title       varchar(200)   NOT NULL,
            unit_price  numeric(12, 2) NOT NULL CHECK (unit_price >= 0),
            quantity    integer        NOT NULL CHECK (quantity > 0),
            UNIQUE (order_id, product_id)
        )
        """
    )
    op.execute("CREATE INDEX order_items_product_idx ON orders.order_items (product_id)")

    op.execute(
        """
        CREATE TABLE orders.order_status_history (
            id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            order_id    uuid NOT NULL REFERENCES orders.orders (id) ON DELETE CASCADE,
            from_status orders.order_status,
            to_status   orders.order_status NOT NULL,
            changed_at  timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        """
        CREATE INDEX order_status_history_order_idx
            ON orders.order_status_history (order_id, changed_at)
        """
    )


def downgrade() -> None:
    # public.set_updated_at не удаляем: её используют catalog и reviews
    op.execute("DROP SCHEMA orders CASCADE")
