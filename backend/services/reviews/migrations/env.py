"""Alembic env: миграции одной схемы под общим advisory lock.

- URL берётся из DATABASE_URL.
- Таблица версий у каждого сервиса своя (public.alembic_version_<service>),
  поэтому downgrade с DROP SCHEMA не удаляет историю миграций.
- Все сервисы берут один и тот же advisory lock: реплики и соседние сервисы
  не применяют миграции одновременно (общая функция public.set_updated_at).
"""

from alembic import context
from sqlalchemy import create_engine, text

from app.core import database_url

SERVICE = "reviews"
LOCK_KEY = "marketplace-migrations"


def run_migrations_offline() -> None:
    context.configure(
        url=database_url(),
        literal_binds=True,
        version_table=f"alembic_version_{SERVICE}",
        version_table_schema="public",
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = create_engine(database_url())
    with engine.connect() as conn:
        conn.execute(text("SELECT pg_advisory_lock(hashtext(:k))"), {"k": LOCK_KEY})
        conn.commit()
        try:
            context.configure(
                connection=conn,
                version_table=f"alembic_version_{SERVICE}",
                version_table_schema="public",
            )
            with context.begin_transaction():
                context.run_migrations()
        finally:
            conn.execute(text("SELECT pg_advisory_unlock(hashtext(:k))"), {"k": LOCK_KEY})
            conn.commit()
    engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
