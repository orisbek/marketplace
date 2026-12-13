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
        conn.execute(text("TRUNCATE orders.orders CASCADE"))
    yield


@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        yield c


class FakeCatalog:
    """Заменяет REST-вызовы catalog: те же ответы и ошибки, что у CatalogClient."""

    def __init__(self):
        self.products: dict[str, dict] = {}
        self.released: list[list[dict]] = []
        self.down = False

    def add(self, title="Наушники", price="100.00", stock=10, currency="KZT", active=True) -> str:
        import uuid

        pid = str(uuid.uuid4())
        self.products[pid] = {
            "title": title,
            "price": price,
            "stock": stock,
            "currency": currency,
            "active": active,
        }
        return pid

    def _check_up(self):
        from app.core import UpstreamError

        if self.down:
            raise UpstreamError(503, "Сервис catalog недоступен")

    def reserve(self, items):
        from app.clients import Reserved
        from app.core import UpstreamError

        self._check_up()
        for i in items:
            p = self.products.get(i["product_id"])
            if p is None:
                raise UpstreamError(422, f"Товар {i['product_id']} не найден")
            if not p["active"]:
                raise UpstreamError(409, f"Товар «{p['title']}» сейчас не продаётся")
            if p["stock"] < i["quantity"]:
                raise UpstreamError(409, f"Недостаточно товара «{p['title']}»")
        result = []
        for i in items:
            p = self.products[i["product_id"]]
            p["stock"] -= i["quantity"]
            result.append(
                Reserved(
                    product_id=i["product_id"],
                    title=p["title"],
                    unit_price=p["price"],
                    currency=p["currency"],
                    quantity=i["quantity"],
                )
            )
        return result

    def release(self, items):
        self._check_up()
        self.released.append(items)
        for i in items:
            self.products[i["product_id"]]["stock"] += i["quantity"]


@pytest.fixture
def catalog(client):
    from app.clients import get_catalog
    from app.main import app

    fake = FakeCatalog()
    app.dependency_overrides[get_catalog] = lambda: fake
    yield fake
    app.dependency_overrides.clear()
