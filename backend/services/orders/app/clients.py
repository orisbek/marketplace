"""REST-клиент catalog: резерв и возврат остатков."""

import os
import uuid
from decimal import Decimal

from pydantic import BaseModel

from app.core import UpstreamError, call_service, error_detail, logger


class Reserved(BaseModel):
    product_id: uuid.UUID
    title: str
    unit_price: Decimal
    currency: str
    quantity: int


class CatalogClient:
    def __init__(self, base_url: str | None = None):
        self.base_url = base_url or os.getenv("CATALOG_URL", "http://catalog:8000")

    def reserve(self, items: list[dict]) -> list[Reserved]:
        """Атомарно списать остатки. 404 товара -> 422, нехватка/не продаётся -> 409."""
        r = call_service(
            "catalog", self.base_url, "POST", "/internal/stock/reserve", json={"items": items}
        )
        if r.status_code == 200:
            return [Reserved(**i) for i in r.json()["items"]]
        if r.status_code == 404:
            raise UpstreamError(422, error_detail(r))
        if r.status_code == 409:
            raise UpstreamError(409, error_detail(r))
        logger.error(
            "catalog reserve failed",
            extra={"fields": {"status": r.status_code, "body": r.text[:500]}},
        )
        raise UpstreamError(502, "Ошибка сервиса catalog")

    def release(self, items: list[dict]) -> None:
        r = call_service(
            "catalog", self.base_url, "POST", "/internal/stock/release", json={"items": items}
        )
        if r.status_code != 204:
            logger.error(
                "catalog release failed",
                extra={"fields": {"status": r.status_code, "body": r.text[:500]}},
            )
            raise UpstreamError(502, "Ошибка сервиса catalog")


def get_catalog() -> CatalogClient:
    return CatalogClient()
