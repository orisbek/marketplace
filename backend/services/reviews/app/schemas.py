"""Pydantic-схемы запросов и ответов reviews."""

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, computed_field

from app.models import ReviewStatus


class ReviewIn(BaseModel):
    rating: Annotated[int, Field(ge=1, le=5)]
    text: Annotated[str, StringConstraints(strip_whitespace=True, max_length=5000)] = ""
    # Если указан - отзыв помечается как подтверждённая покупка (проверяется в orders)
    order_id: uuid.UUID | None = None


class ReviewOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    product_id: uuid.UUID
    author_id: uuid.UUID
    order_id: uuid.UUID | None
    rating: int
    text: str
    status: ReviewStatus
    created_at: datetime
    updated_at: datetime

    @computed_field
    @property
    def verified_purchase(self) -> bool:
        return self.order_id is not None


class RatingOut(BaseModel):
    product_id: uuid.UUID
    average: float | None
    count: int
    distribution: dict[int, int]
