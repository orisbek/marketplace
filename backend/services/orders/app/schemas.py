"""Pydantic-схемы запросов и ответов orders."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from app.models import OrderStatus


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class OrderItemIn(BaseModel):
    product_id: uuid.UUID
    quantity: Annotated[int, Field(ge=1, le=1000)]


class OrderCreate(BaseModel):
    items: Annotated[list[OrderItemIn], Field(min_length=1, max_length=50)]


class OrderItemOut(ORMModel):
    product_id: uuid.UUID
    title: str
    unit_price: Decimal
    quantity: int


class OrderOut(ORMModel):
    id: uuid.UUID
    buyer_id: uuid.UUID
    status: OrderStatus
    total_amount: Decimal
    currency: str
    items: list[OrderItemOut]
    created_at: datetime
    updated_at: datetime


class StatusUpdate(BaseModel):
    status: OrderStatus


class HistoryOut(ORMModel):
    from_status: OrderStatus | None
    to_status: OrderStatus
    changed_at: datetime
