"""Тесты идут на настоящем PostgreSQL.

Если задан TEST_DATABASE_URL - используется он, иначе поднимается контейнер
postgres:17 через testcontainers (нужен Docker). Схема создаётся миграциями,
заодно проверяется их обратимость (upgrade -> downgrade -> upgrade).
"""

import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
_container = None


def pytest_configure(config):
    global _container
    if not os.getenv("TEST_DATABASE_URL"):
        from testcontainers.postgres import PostgresContainer

        _container = PostgresContainer("postgres:17-alpine", driver="psycopg")
        _container.start()
        os.environ["TEST_DATABASE_URL"] = _container.get_connection_url()
    os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
    os.environ["INTERNAL_TOKEN"] = "test-token"


def pytest_unconfigure(config):
    if _container is not None:
        _container.stop()


@pytest.fixture(scope="session")
def migrated():
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(ROOT / "alembic.ini"))
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")


@pytest.fixture(autouse=True)
def clean_db(migrated):
    from sqlalchemy import text

    from app.core import get_engine

    with get_engine().begin() as conn:
        conn.execute(text("TRUNCATE catalog.categories, catalog.products CASCADE"))
    yield


@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        yield c
