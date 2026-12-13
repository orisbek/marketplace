"""Точка входа контейнера: миграции -> (демо-данные) -> uvicorn.

RUN_MIGRATIONS=false отключает миграции (например, если их запускает отдельный Job).
Параллельный старт нескольких реплик безопасен: миграции идут под advisory lock.
"""

import os
from pathlib import Path

from app.core import setup_logging

ROOT = Path(__file__).resolve().parent.parent


def _flag(name: str, default: str) -> bool:
    return os.getenv(name, default).lower() in ("1", "true", "yes")


def main() -> None:
    setup_logging()  # JSON и для логов Alembic
    if _flag("RUN_MIGRATIONS", "true"):
        from alembic import command
        from alembic.config import Config

        command.upgrade(Config(str(ROOT / "alembic.ini")), "head")

    if _flag("SEED_DEMO_DATA", "false"):
        from app.seed import seed

        seed()

    import uvicorn

    # log_config=None: uvicorn не ставит свои обработчики, его логи идут в JSON через root
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=8000,
        proxy_headers=True,
        forwarded_allow_ips="*",
        access_log=False,  # access-лог пишет middleware в JSON
        log_config=None,
    )


if __name__ == "__main__":
    main()
