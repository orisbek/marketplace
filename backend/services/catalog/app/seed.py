"""Демо-данные для локального запуска (SEED_DEMO_DATA=true). В облаке не включать.

Повторный запуск ничего не дублирует (ON CONFLICT DO NOTHING).
"""

from sqlalchemy import text

from app.core import get_engine, logger

SEED_SQL = """
INSERT INTO catalog.categories (id, name, slug) VALUES
    ('00000000-0000-0000-0000-000000000101', 'Электроника', 'electronics'),
    ('00000000-0000-0000-0000-000000000102', 'Одежда', 'clothes')
ON CONFLICT DO NOTHING;

INSERT INTO catalog.products
    (id, seller_id, category_id, title, description, price, stock, status)
VALUES
    ('00000000-0000-0000-0000-000000000201', '00000000-0000-0000-0000-000000000001',
     '00000000-0000-0000-0000-000000000101', 'Наушники', 'Беспроводные', 24990.00, 10, 'active'),
    ('00000000-0000-0000-0000-000000000202', '00000000-0000-0000-0000-000000000001',
     '00000000-0000-0000-0000-000000000102', 'Футболка', 'Хлопок, M', 5990.00, 50, 'draft')
ON CONFLICT DO NOTHING;
"""


def seed() -> None:
    with get_engine().begin() as conn:
        for statement in filter(str.strip, SEED_SQL.split(";")):
            conn.execute(text(statement))
    logger.info("demo data seeded")


if __name__ == "__main__":
    seed()
