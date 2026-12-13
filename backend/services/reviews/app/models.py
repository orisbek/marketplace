"""ORM-модели схемы reviews. DDL - в миграциях (migrations/versions)."""

import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, FetchedValue, SmallInteger, Text
from sqlalchemy.dialects.postgresql import ENUM, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

SCHEMA = "reviews"


class Base(DeclarativeBase):
    pass


class ReviewStatus(enum.StrEnum):
    PUBLISHED = "published"
    HIDDEN = "hidden"


class Review(Base):
    __tablename__ = "reviews"
    __table_args__ = {"schema": SCHEMA}
    __mapper_args__ = {"eager_defaults": True}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    author_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    order_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    rating: Mapped[int] = mapped_column(SmallInteger)
    text: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[ReviewStatus] = mapped_column(
        ENUM(
            ReviewStatus,
            name="review_status",
            schema=SCHEMA,
            create_type=False,
            values_callable=lambda e: [m.value for m in e],
        ),
        default=ReviewStatus.PUBLISHED,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=FetchedValue()
    )
    # Значение ставит триггер set_updated_at, ORM перечитывает его после UPDATE
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=FetchedValue(), server_onupdate=FetchedValue()
    )
