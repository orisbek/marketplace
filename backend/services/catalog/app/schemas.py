"""Pydantic-схемы запросов и ответов catalog."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.models import ModerationStatus, ProductStatus

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Money = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]
Currency = Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- категории ---


class CategoryIn(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    slug: Annotated[str, StringConstraints(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=100)]
    parent_id: uuid.UUID | None = None


class CategoryOut(ORMModel):
    id: uuid.UUID
    parent_id: uuid.UUID | None
    name: str
    slug: str
    created_at: datetime


# --- товары ---


class ProductIn(BaseModel):
    title: Title
    description: Annotated[str, StringConstraints(max_length=10_000)] = ""
    price: Money
    currency: Currency = "KZT"
    stock: Annotated[int, Field(ge=0, le=1_000_000)] = 0
    category_id: uuid.UUID | None = None


class ImageOut(ORMModel):
    id: uuid.UUID
    position: int
    content_type: str | None
    moderation_status: ModerationStatus
    processed_key: str | None
    photo_url: str | None = None


class ProductOut(ORMModel):
    id: uuid.UUID
    seller_id: uuid.UUID
    category_id: uuid.UUID | None
    title: str
    description: str
    price: Decimal
    currency: str
    stock: int
    status: ProductStatus
    images: list[ImageOut]
    created_at: datetime
    updated_at: datetime


ProductSort = Literal["new", "price_asc", "price_desc"]

# --- загрузка фото ---

ALLOWED_IMAGE_TYPES = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}


class UploadUrlIn(BaseModel):
    content_type: Literal["image/jpeg", "image/png", "image/webp"]


class UploadUrlOut(BaseModel):
    image_id: uuid.UUID
    raw_key: str
    upload_url: str
    method: Literal["PUT"] = "PUT"
    headers: dict[str, str]
    expires_in: int


# --- внутренний API (для orders и reviews) ---


class StockItem(BaseModel):
    product_id: uuid.UUID
    quantity: Annotated[int, Field(ge=1, le=1000)]


class StockRequest(BaseModel):
    items: Annotated[list[StockItem], Field(min_length=1, max_length=50)]


class ReservedItem(BaseModel):
    product_id: uuid.UUID
    title: str
    unit_price: Decimal
    currency: str
    quantity: int


class StockReserveOut(BaseModel):
    items: list[ReservedItem]


class InternalProductOut(ORMModel):
    id: uuid.UUID
    seller_id: uuid.UUID
    title: str
    price: Decimal
    currency: str
    status: ProductStatus
