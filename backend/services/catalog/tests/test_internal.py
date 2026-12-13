"""Внутренний API для orders и reviews: резерв/возврат остатков, товар по id."""

import threading
import uuid

from sqlalchemy import text

from app.core import get_engine

SELLER = "00000000-0000-0000-0000-000000000001"
TOKEN = {"X-Internal-Token": "test-token"}


def product(title="Наушники", price="100.00", stock=5, status="active") -> str:
    pid = str(uuid.uuid4())
    with get_engine().begin() as conn:
        conn.execute(
            text(
                "INSERT INTO catalog.products (id, seller_id, title, price, stock, status) "
                "VALUES (:id, :s, :t, :p, :st, :status)"
            ),
            {"id": pid, "s": SELLER, "t": title, "p": price, "st": stock, "status": status},
        )
    return pid


def stock(pid: str) -> int:
    with get_engine().connect() as conn:
        return conn.scalar(text("SELECT stock FROM catalog.products WHERE id = :id"), {"id": pid})


def reserve(client, items, headers=TOKEN):
    return client.post("/internal/stock/reserve", json={"items": items}, headers=headers)


def test_token_required(client):
    pid = product()
    assert reserve(client, [{"product_id": pid, "quantity": 1}], headers={}).status_code == 403
    bad = reserve(client, [{"product_id": pid, "quantity": 1}], headers={"X-Internal-Token": "x"})
    assert bad.status_code == 403
    assert client.get(f"/internal/products/{pid}").status_code == 403


def test_reserve_snapshot_and_merge(client):
    a = product("Наушники", "100.50", stock=5)
    b = product("Чехол", "10.00", stock=2)

    r = reserve(
        client,
        [
            {"product_id": a, "quantity": 2},
            {"product_id": b, "quantity": 1},
            {"product_id": a, "quantity": 1},  # дубль позиции складывается
        ],
    )
    assert r.status_code == 200, r.text
    items = {i["product_id"]: i for i in r.json()["items"]}
    assert items[a] == {
        "product_id": a,
        "title": "Наушники",
        "unit_price": "100.50",
        "currency": "KZT",
        "quantity": 3,
    }
    assert stock(a) == 2
    assert stock(b) == 1


def test_reserve_is_all_or_nothing(client):
    a = product(stock=5)
    b = product("Чехол", stock=1)

    r = reserve(client, [{"product_id": a, "quantity": 2}, {"product_id": b, "quantity": 2}])
    assert r.status_code == 409
    assert "доступно 1" in r.json()["detail"]
    assert stock(a) == 5  # первая позиция тоже не списана
    assert stock(b) == 1


def test_reserve_errors(client):
    missing = str(uuid.uuid4())
    assert reserve(client, [{"product_id": missing, "quantity": 1}]).status_code == 404

    draft = product(status="draft")
    r = reserve(client, [{"product_id": draft, "quantity": 1}])
    assert r.status_code == 409
    assert "не продаётся" in r.json()["detail"]

    assert reserve(client, []).status_code == 422


def test_release(client):
    a = product(stock=5)
    reserve(client, [{"product_id": a, "quantity": 3}])
    r = client.post(
        "/internal/stock/release", json={"items": [{"product_id": a, "quantity": 3}]}, headers=TOKEN
    )
    assert r.status_code == 204
    assert stock(a) == 5


def test_concurrent_reserve_never_oversells(client):
    """10 параллельных заказов по 1 шт. на остаток 3: успешных ровно 3, остаток 0."""
    a = product(stock=3)
    results = []

    def buy():
        results.append(reserve(client, [{"product_id": a, "quantity": 1}]).status_code)

    threads = [threading.Thread(target=buy) for _ in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert results.count(200) == 3
    assert results.count(409) == 7
    assert stock(a) == 0


def test_internal_product_any_status(client):
    pid = product(status="archived")
    r = client.get(f"/internal/products/{pid}", headers=TOKEN)
    assert r.status_code == 200
    assert r.json()["status"] == "archived"
    assert client.get(f"/internal/products/{uuid.uuid4()}", headers=TOKEN).status_code == 404
