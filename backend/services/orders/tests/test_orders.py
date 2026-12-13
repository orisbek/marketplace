import uuid

import httpx

BUYER = str(uuid.uuid4())
OTHER = str(uuid.uuid4())


def h(user: str) -> dict:
    return {"X-User-Id": user}


def create(client, items, user=BUYER):
    return client.post("/orders", json={"items": items}, headers=h(user))


def set_status(client, order_id, status, user=BUYER):
    return client.patch(f"/orders/{order_id}/status", json={"status": status}, headers=h(user))


# --- создание ---


def test_create_order(client, catalog):
    a = catalog.add("Наушники", "100.50", stock=5)
    b = catalog.add("Чехол", "10.00", stock=5)

    r = create(
        client,
        [
            {"product_id": a, "quantity": 2},
            {"product_id": b, "quantity": 1},
            {"product_id": a, "quantity": 1},  # дубль складывается в одну позицию
        ],
    )
    assert r.status_code == 201, r.text
    order = r.json()
    assert order["buyer_id"] == BUYER
    assert order["status"] == "created"
    assert order["total_amount"] == "311.50"  # 3 * 100.50 + 10.00
    assert order["currency"] == "KZT"
    assert {(i["product_id"], i["quantity"]) for i in order["items"]} == {(a, 3), (b, 1)}
    assert catalog.products[a]["stock"] == 2

    history = client.get(f"/orders/{order['id']}/history", headers=h(BUYER)).json()
    assert [(x["from_status"], x["to_status"]) for x in history] == [(None, "created")]


def test_price_snapshot(client, catalog):
    """Цена в заказе фиксируется: изменение цены в каталоге заказ не трогает."""
    a = catalog.add(price="100.00")
    order = create(client, [{"product_id": a, "quantity": 1}]).json()
    catalog.products[a]["price"] = "999.00"
    again = client.get(f"/orders/{order['id']}", headers=h(BUYER)).json()
    assert again["items"][0]["unit_price"] == "100.00"
    assert again["total_amount"] == "100.00"


def test_create_errors_from_catalog(client, catalog):
    a = catalog.add(stock=1)
    r = create(client, [{"product_id": a, "quantity": 2}])
    assert r.status_code == 409
    assert "Недостаточно" in r.json()["detail"]

    r = create(client, [{"product_id": str(uuid.uuid4()), "quantity": 1}])
    assert r.status_code == 422

    catalog.down = True
    r = create(client, [{"product_id": a, "quantity": 1}])
    assert r.status_code == 503

    assert client.get("/orders", headers=h(BUYER)).json()["total"] == 0


def test_mixed_currency_rolls_back_reservation(client, catalog):
    a = catalog.add(currency="KZT", stock=5)
    b = catalog.add(currency="USD", stock=5)
    r = create(client, [{"product_id": a, "quantity": 1}, {"product_id": b, "quantity": 1}])
    assert r.status_code == 422
    assert catalog.products[a]["stock"] == 5  # резерв возвращён
    assert catalog.products[b]["stock"] == 5
    assert client.get("/orders", headers=h(BUYER)).json()["total"] == 0


def test_validation(client, catalog):
    assert create(client, []).status_code == 422
    a = catalog.add()
    assert create(client, [{"product_id": a, "quantity": 0}]).status_code == 422
    assert client.post("/orders", json={"items": []}).status_code == 401


# --- просмотр ---


def test_orders_visible_only_to_buyer(client, catalog):
    a = catalog.add()
    order = create(client, [{"product_id": a, "quantity": 1}]).json()
    create(client, [{"product_id": a, "quantity": 1}], user=OTHER)

    assert client.get(f"/orders/{order['id']}", headers=h(OTHER)).status_code == 404
    mine = client.get("/orders", headers=h(BUYER)).json()
    assert mine["total"] == 1
    assert mine["items"][0]["id"] == order["id"]


def test_list_filter_and_pagination(client, catalog):
    a = catalog.add(stock=100)
    ids = [create(client, [{"product_id": a, "quantity": 1}]).json()["id"] for _ in range(3)]
    set_status(client, ids[0], "cancelled")

    created = client.get("/orders", params={"status": "created"}, headers=h(BUYER)).json()
    assert created["total"] == 2

    page = client.get("/orders", params={"limit": 2, "offset": 2}, headers=h(BUYER)).json()
    assert page["total"] == 3
    assert len(page["items"]) == 1


# --- статусы ---


def test_full_lifecycle(client, catalog):
    a = catalog.add()
    order_id = create(client, [{"product_id": a, "quantity": 1}]).json()["id"]

    for status in ("paid", "shipped", "delivered"):
        r = set_status(client, order_id, status)
        assert r.status_code == 200, r.text
        assert r.json()["status"] == status

    history = client.get(f"/orders/{order_id}/history", headers=h(BUYER)).json()
    assert [x["to_status"] for x in history] == ["created", "paid", "shipped", "delivered"]
    assert history[1]["from_status"] == "created"


def test_invalid_transitions(client, catalog):
    a = catalog.add()
    order_id = create(client, [{"product_id": a, "quantity": 1}]).json()["id"]

    assert set_status(client, order_id, "delivered").status_code == 409
    assert set_status(client, order_id, "created").status_code == 409
    set_status(client, order_id, "paid")
    set_status(client, order_id, "shipped")
    assert set_status(client, order_id, "cancelled").status_code == 409  # уже отправлен
    assert set_status(client, str(uuid.uuid4()), "paid").status_code == 404


def test_only_buyer_can_pay_or_cancel(client, catalog):
    a = catalog.add()
    order_id = create(client, [{"product_id": a, "quantity": 1}]).json()["id"]
    assert set_status(client, order_id, "paid", user=OTHER).status_code == 403
    assert set_status(client, order_id, "cancelled", user=OTHER).status_code == 403


def test_cancel_returns_stock(client, catalog):
    a = catalog.add(stock=5)
    order_id = create(client, [{"product_id": a, "quantity": 3}]).json()["id"]
    assert catalog.products[a]["stock"] == 2

    r = set_status(client, order_id, "cancelled")
    assert r.status_code == 200
    assert catalog.products[a]["stock"] == 5
    assert catalog.released == [[{"product_id": a, "quantity": 3}]]


def test_cancel_when_catalog_down_keeps_order(client, catalog):
    a = catalog.add()
    order_id = create(client, [{"product_id": a, "quantity": 1}]).json()["id"]
    catalog.down = True
    assert set_status(client, order_id, "cancelled").status_code == 503
    catalog.down = False
    assert client.get(f"/orders/{order_id}", headers=h(BUYER)).json()["status"] == "created"


# --- внутренний API ---


def test_internal_get_order(client, catalog):
    a = catalog.add()
    order_id = create(client, [{"product_id": a, "quantity": 1}]).json()["id"]
    assert client.get(f"/internal/orders/{order_id}").status_code == 403
    r = client.get(f"/internal/orders/{order_id}", headers={"X-Internal-Token": "test-token"})
    assert r.status_code == 200
    assert r.json()["buyer_id"] == BUYER


# --- настоящий HTTP-клиент catalog ---


def test_catalog_client_maps_errors(monkeypatch):
    """CatalogClient: 404 -> 422, 409 -> 409, 5xx -> 502, сеть -> 503; заголовки передаются."""
    import pytest

    from app import core
    from app.clients import CatalogClient
    from app.core import UpstreamError

    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["token"] = request.headers.get("X-Internal-Token")
        seen["request_id"] = request.headers.get("X-Request-ID")
        status = {"404": 404, "409": 409, "500": 500}[request.url.host]
        return httpx.Response(status, json={"detail": f"ошибка {status}"})

    fake_http = httpx.Client(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(core, "http_client", lambda: fake_http)
    items = [{"product_id": str(uuid.uuid4()), "quantity": 1}]

    for host, expected in (("404", 422), ("409", 409), ("500", 502)):
        with pytest.raises(UpstreamError) as e:
            CatalogClient(f"http://{host}").reserve(items)
        assert e.value.status_code == expected
    assert seen["token"] == "test-token"
    assert seen["request_id"]

    def broken(request):
        raise httpx.ConnectError("connection refused")

    monkeypatch.setattr(
        core, "http_client", lambda: httpx.Client(transport=httpx.MockTransport(broken))
    )
    with pytest.raises(UpstreamError) as e:
        CatalogClient("http://catalog").reserve(items)
    assert e.value.status_code == 503
