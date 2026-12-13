"""Бизнес-логика reviews.

- Отзыв можно оставить на товар, который продавался (active или archived):
  проверка через catalog.
- Один отзыв от пользователя на товар (UNIQUE в БД).
- order_id необязателен. Если указан, orders должен подтвердить: заказ этого
  пользователя, доставлен и содержит товар. Тогда verified_purchase = true.
- Автор может скрыть свой отзыв (status = hidden), в выдаче и рейтинге его нет.
  Новый отзыв того же автора на тот же товар публикует скрытый заново.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.clients import CatalogClient, OrdersClient, get_catalog, get_orders
from app.core import CurrentUser, DbSession, Page, logger
from app.models import Review, ReviewStatus
from app.schemas import RatingOut, ReviewIn, ReviewOut

REVIEWABLE_PRODUCT_STATUSES = {"active", "archived"}

Catalog = Annotated[CatalogClient, Depends(get_catalog)]
Orders = Annotated[OrdersClient, Depends(get_orders)]

router = APIRouter(tags=["reviews"])


def _published(product_id: uuid.UUID):
    return select(Review).where(
        Review.product_id == product_id, Review.status == ReviewStatus.PUBLISHED
    )


@router.get("/products/{product_id}/reviews", response_model=Page[ReviewOut])
def list_reviews(
    product_id: uuid.UUID,
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    stmt = _published(product_id)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    reviews = db.scalars(
        stmt.order_by(Review.created_at.desc(), Review.id).limit(limit).offset(offset)
    ).all()
    return Page(items=reviews, total=total, limit=limit, offset=offset)


@router.get("/products/{product_id}/rating", response_model=RatingOut)
def product_rating(product_id: uuid.UUID, db: DbSession):
    """Средняя оценка и распределение по звёздам (только опубликованные отзывы)."""
    rows = db.execute(
        select(Review.rating, func.count())
        .where(Review.product_id == product_id, Review.status == ReviewStatus.PUBLISHED)
        .group_by(Review.rating)
    ).all()
    distribution = {star: 0 for star in range(1, 6)}
    distribution.update({rating: count for rating, count in rows})
    count = sum(distribution.values())
    average = round(sum(star * n for star, n in distribution.items()) / count, 2) if count else None
    return RatingOut(product_id=product_id, average=average, count=count, distribution=distribution)


@router.post("/products/{product_id}/reviews", response_model=ReviewOut, status_code=201)
def create_review(
    product_id: uuid.UUID,
    body: ReviewIn,
    db: DbSession,
    user: CurrentUser,
    catalog: Catalog,
    orders: Orders,
):
    product = catalog.get_product(product_id)
    if product is None or product.status not in REVIEWABLE_PRODUCT_STATUSES:
        raise HTTPException(404, "Товар не найден")

    if body.order_id is not None:
        order = orders.get_order(body.order_id)
        # Чужой и несуществующий заказ дают одну ошибку: не раскрываем чужие заказы
        if order is None or order.buyer_id != user:
            raise HTTPException(422, "Заказ не найден")
        if order.status != "delivered":
            raise HTTPException(422, "Отзыв с подтверждением покупки - после доставки заказа")
        if all(i.product_id != product_id for i in order.items):
            raise HTTPException(422, "В заказе нет этого товара")

    fields = {"order_id": body.order_id, "rating": body.rating, "text": body.text}
    review = db.scalar(
        select(Review).where(Review.product_id == product_id, Review.author_id == user)
    )
    if review is not None and review.status == ReviewStatus.PUBLISHED:
        raise HTTPException(409, "Вы уже оставили отзыв на этот товар")
    if review is not None:
        # Ранее скрытый отзыв (UNIQUE product_id + author_id): публикуем заново с новым текстом
        for name, value in fields.items():
            setattr(review, name, value)
        review.status = ReviewStatus.PUBLISHED
    else:
        review = Review(product_id=product_id, author_id=user, **fields)
        db.add(review)
    try:
        db.commit()
    except IntegrityError as e:
        raise HTTPException(409, "Вы уже оставили отзыв на этот товар") from e
    logger.info(
        "review created",
        extra={"fields": {"review_id": str(review.id), "product_id": str(product_id)}},
    )
    return review


@router.delete("/reviews/{review_id}", status_code=204)
def hide_review(review_id: uuid.UUID, db: DbSession, user: CurrentUser):
    """Автор скрывает свой отзыв."""
    review = db.get(Review, review_id)
    if review is None or review.status == ReviewStatus.HIDDEN:
        raise HTTPException(404, "Отзыв не найден")
    if review.author_id != user:
        raise HTTPException(403, "Скрыть отзыв может только автор")
    review.status = ReviewStatus.HIDDEN
    db.commit()
    return Response(status_code=204)
