"""REST-клиенты catalog и orders."""

import os
import uuid

from pydantic import BaseModel

from app.core import UpstreamError, call_service, logger


class ProductInfo(BaseModel):
    id: uuid.UUID
    status: str


class OrderItemInfo(BaseModel):
    product_id: uuid.UUID


class OrderInfo(BaseModel):
    id: uuid.UUID
    buyer_id: uuid.UUID
    status: str
    items: list[OrderItemInfo]


def _unexpected(name: str, status: int, body: str) -> UpstreamError:
    logger.error(f"{name} call failed", extra={"fields": {"status": status, "body": body[:500]}})
    return UpstreamError(502, f"Ошибка сервиса {name}")


class CatalogClient:
    def __init__(self, base_url: str | None = None):
        self.base_url = base_url or os.getenv("CATALOG_URL", "http://catalog:8000")

    def get_product(self, product_id: uuid.UUID) -> ProductInfo | None:
        r = call_service("catalog", self.base_url, "GET", f"/internal/products/{product_id}")
        if r.status_code == 404:
            return None
        if r.status_code != 200:
            raise _unexpected("catalog", r.status_code, r.text)
        return ProductInfo(**r.json())


class OrdersClient:
    def __init__(self, base_url: str | None = None):
        self.base_url = base_url or os.getenv("ORDERS_URL", "http://orders:8000")

    def get_order(self, order_id: uuid.UUID) -> OrderInfo | None:
        r = call_service("orders", self.base_url, "GET", f"/internal/orders/{order_id}")
        if r.status_code == 404:
            return None
        if r.status_code != 200:
            raise _unexpected("orders", r.status_code, r.text)
        return OrderInfo(**r.json())


def get_catalog() -> CatalogClient:
    return CatalogClient()


def get_orders() -> OrdersClient:
    return OrdersClient()
