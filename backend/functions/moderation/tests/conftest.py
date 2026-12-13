"""Тесты функции на настоящем PostgreSQL со схемой catalog.

Схема создаётся миграцией сервиса catalog (единственный источник DDL).
БД: TEST_DATABASE_URL или контейнер postgres:17 через testcontainers.
"""

import importlib.util
import os
import uuid
from pathlib import Path

import psycopg
import pytest
from moderation import Settings

CATALOG_MIGRATIONS = (
    Path(__file__).resolve().parents[3] / "services" / "catalog" / "migrations" / "versions"
)
_container = None


def pytest_configure(config):
    global _container
    if not os.getenv("TEST_DATABASE_URL"):
        from testcontainers.postgres import PostgresContainer

        _container = PostgresContainer("postgres:17-alpine", driver=None)
        _container.start()
        os.environ["TEST_DATABASE_URL"] = _container.get_connection_url()


def pytest_unconfigure(config):
    if _container is not None:
        _container.stop()


def db_url() -> str:
    return os.environ["TEST_DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://")


class _Op:
    """Минимальная замена alembic.op: миграции catalog используют только op.execute."""

    def __init__(self, conn):
        self.conn = conn

    def execute(self, sql: str) -> None:
        self.conn.execute(sql)


@pytest.fixture(scope="session")
def schema():
    with psycopg.connect(db_url(), autocommit=True) as conn:
        conn.execute("DROP SCHEMA IF EXISTS catalog CASCADE")
        for path in sorted(CATALOG_MIGRATIONS.glob("*.py")):
            spec = importlib.util.spec_from_file_location(path.stem, path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            module.op = _Op(conn)
            module.upgrade()


@pytest.fixture
def db(schema):
    with psycopg.connect(db_url(), autocommit=True) as conn:
        conn.execute("TRUNCATE catalog.categories, catalog.products CASCADE")
        yield conn


@pytest.fixture
def settings():
    return Settings(database_url=db_url(), processed_bucket="processed-test")


class FakeStorage:
    def __init__(self):
        self.objects: dict[tuple[str, str], tuple[bytes, str]] = {}
        self.copies: list[tuple[str, str, str]] = []
        self.fail_copy = False

    def put(self, bucket, key, data=b"\xff\xd8 jpeg", content_type="image/jpeg"):
        self.objects[(bucket, key)] = (data, content_type)

    def get(self, bucket, key):
        from moderation import PermanentError

        if (bucket, key) not in self.objects:
            raise PermanentError(f"Объект {bucket}/{key} не найден")
        return self.objects[(bucket, key)]

    def copy(self, src_bucket, key, dst_bucket):
        from moderation import TransientError

        if self.fail_copy:
            raise TransientError("copy failed")
        self.copies.append((src_bucket, key, dst_bucket))


class FakeVision:
    def __init__(self):
        self.scores = {"adult": 0.01, "gruesome": 0.01, "text": 0.2, "watermarks": 0.0}
        self.error: Exception | None = None
        self.calls = 0

    def classify(self, image, mime_type):
        self.calls += 1
        if self.error:
            raise self.error
        return dict(self.scores), {"results": [{"results": [{"classification": {}}]}]}


@pytest.fixture
def storage():
    return FakeStorage()


@pytest.fixture
def vision():
    return FakeVision()


class Catalog:
    """Подготовка данных в схеме catalog."""

    def __init__(self, conn):
        self.conn = conn

    def product(self, status="pending_moderation") -> str:
        pid = str(uuid.uuid4())
        self.conn.execute(
            "INSERT INTO catalog.products (id, seller_id, title, price, status) "
            "VALUES (%s, %s, 'Наушники', 100, %s)",
            (pid, str(uuid.uuid4()), status),
        )
        return pid

    def image(self, product_id, status="pending") -> str:
        iid = str(uuid.uuid4())
        self.conn.execute(
            "INSERT INTO catalog.product_images "
            "(id, product_id, raw_key, content_type, moderation_status) "
            "VALUES (%s, %s, %s, 'image/jpeg', %s)",
            (iid, product_id, self.key(product_id, iid), status),
        )
        return iid

    @staticmethod
    def key(product_id, image_id) -> str:
        return f"products/{product_id}/{image_id}.jpg"

    def product_status(self, pid) -> str:
        return self.conn.execute(
            "SELECT status FROM catalog.products WHERE id = %s", (pid,)
        ).fetchone()[0]

    def image_row(self, iid):
        return self.conn.execute(
            "SELECT moderation_status, processed_key FROM catalog.product_images WHERE id = %s",
            (iid,),
        ).fetchone()

    def moderations(self, iid):
        return self.conn.execute(
            "SELECT verdict, scores, error FROM catalog.image_moderations WHERE image_id = %s",
            (iid,),
        ).fetchall()


@pytest.fixture
def catalog(db):
    return Catalog(db)
