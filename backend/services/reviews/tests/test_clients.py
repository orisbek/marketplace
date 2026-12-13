"""Настоящие REST-клиенты catalog и orders на подменённом транспорте httpx."""

import uuid

import httpx
import pytest

from app import core
from app.clients import CatalogClient, OrdersClient
from app.core import UpstreamError


def use_transport(monkeypatch, handler):
    client = httpx.Client(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(core, "http_client", lambda: client)


def test_catalog_client(monkeypatch):
    pid = uuid.uuid4()
    seen = {}

    def handler(request):
        seen["path"] = request.url.path
        seen["token"] = request.headers["X-Internal-Token"]
        if request.url.host == "missing":
            return httpx.Response(404, json={"detail": "Товар не найден"})
        if request.url.host == "broken":
            return httpx.Response(500, text="boom")
        return httpx.Response(200, json={"id": str(pid), "status": "active", "title": "x"})

    use_transport(monkeypatch, handler)
    assert CatalogClient("http://ok").get_product(pid).status == "active"
    assert seen == {"path": f"/internal/products/{pid}", "token": "test-token"}
    assert CatalogClient("http://missing").get_product(pid) is None
    with pytest.raises(UpstreamError) as e:
        CatalogClient("http://broken").get_product(pid)
    assert e.value.status_code == 502


def test_orders_client(monkeypatch):
    oid, buyer, pid = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    body = {
        "id": str(oid),
        "buyer_id": str(buyer),
        "status": "delivered",
        "items": [{"product_id": str(pid), "title": "x", "unit_price": "1.00", "quantity": 1}],
    }
    use_transport(monkeypatch, lambda request: httpx.Response(200, json=body))
    order = OrdersClient("http://orders").get_order(oid)
    assert order.buyer_id == buyer
    assert order.items[0].product_id == pid

    def down(request):
        raise httpx.ConnectError("refused")

    use_transport(monkeypatch, down)
    with pytest.raises(UpstreamError) as e:
        OrdersClient("http://orders").get_order(oid)
    assert e.value.status_code == 503
