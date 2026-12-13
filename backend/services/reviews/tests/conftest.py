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
        conn.execute(text("TRUNCATE reviews.reviews"))
    yield


@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        yield c


class FakeCatalog:
    def __init__(self):
        self.products: dict[str, str] = {}  # id -> status
        self.down = False

    def add(self, status="active") -> str:
        import uuid

        pid = str(uuid.uuid4())
        self.products[pid] = status
        return pid

    def get_product(self, product_id):
        from app.clients import ProductInfo
        from app.core import UpstreamError

        if self.down:
            raise UpstreamError(503, "Сервис catalog недоступен")
        status = self.products.get(str(product_id))
        return None if status is None else ProductInfo(id=product_id, status=status)


class FakeOrders:
    def __init__(self):
        self.orders: dict[str, dict] = {}

    def add(self, buyer_id, product_ids, status="delivered") -> str:
        import uuid

        oid = str(uuid.uuid4())
        self.orders[oid] = {
            "id": oid,
            "buyer_id": buyer_id,
            "status": status,
            "items": [{"product_id": p} for p in product_ids],
        }
        return oid

    def get_order(self, order_id):
        from app.clients import OrderInfo

        order = self.orders.get(str(order_id))
        return None if order is None else OrderInfo(**order)


@pytest.fixture
def fakes(client):
    from app.clients import get_catalog, get_orders
    from app.main import app

    catalog, orders = FakeCatalog(), FakeOrders()
    app.dependency_overrides[get_catalog] = lambda: catalog
    app.dependency_overrides[get_orders] = lambda: orders
    yield catalog, orders
    app.dependency_overrides.clear()
