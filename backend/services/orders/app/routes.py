"""Бизнес-логика orders.

Создание заказа:
    1. catalog атомарно списывает остатки и возвращает снимок title/цены;
    2. заказ сохраняется со статусом created;
    3. если сохранить не удалось - остатки возвращаются в catalog (компенсация).

Статусы:
    created -> paid | cancelled
    paid    -> shipped | cancelled
    shipped -> delivered
Оплатить и отменить может только покупатель. При отмене остатки возвращаются.
"""

import uuid
from collections import defaultdict
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.clients import CatalogClient, get_catalog
from app.core import CurrentUser, DbSession, Page, UpstreamError, logger, require_internal
from app.models import Order, OrderItem, OrderStatus, OrderStatusHistory
from app.schemas import HistoryOut, OrderCreate, OrderOut, StatusUpdate

TRANSITIONS: dict[OrderStatus, set[OrderStatus]] = {
    OrderStatus.CREATED: {OrderStatus.PAID, OrderStatus.CANCELLED},
    OrderStatus.PAID: {OrderStatus.SHIPPED, OrderStatus.CANCELLED},
    OrderStatus.SHIPPED: {OrderStatus.DELIVERED},
    OrderStatus.DELIVERED: set(),
    OrderStatus.CANCELLED: set(),
}
BUYER_ONLY = {OrderStatus.PAID, OrderStatus.CANCELLED}

Catalog = Annotated[CatalogClient, Depends(get_catalog)]

router = APIRouter(tags=["orders"])
internal = APIRouter(
    prefix="/internal", tags=["internal"], dependencies=[Depends(require_internal)]
)


def _own_order(db: Session, order_id: uuid.UUID, user: uuid.UUID) -> Order:
    order = db.get(Order, order_id)
    if order is None or order.buyer_id != user:
        raise HTTPException(404, "Заказ не найден")
    return order


def _stock_items(order: Order) -> list[dict]:
    return [{"product_id": str(i.product_id), "quantity": i.quantity} for i in order.items]


@router.post("/orders", response_model=OrderOut, status_code=201)
def create_order(body: OrderCreate, db: DbSession, user: CurrentUser, catalog: Catalog):
    quantities: dict[uuid.UUID, int] = defaultdict(int)
    for item in body.items:
        quantities[item.product_id] += item.quantity
    stock_items = [{"product_id": str(pid), "quantity": q} for pid, q in quantities.items()]

    reserved = catalog.reserve(stock_items)
    try:
        currencies = {r.currency for r in reserved}
        if len(currencies) > 1:
            raise HTTPException(422, "Товары в разных валютах нельзя оформить одним заказом")
        total = sum((r.unit_price * r.quantity for r in reserved), Decimal("0"))
        order = Order(
            id=uuid.uuid4(),
            buyer_id=user,
            status=OrderStatus.CREATED,
            total_amount=total.quantize(Decimal("0.01")),
            currency=currencies.pop(),
            items=[
                OrderItem(
                    product_id=r.product_id,
                    title=r.title,
                    unit_price=r.unit_price,
                    quantity=r.quantity,
                )
                for r in reserved
            ],
            history=[OrderStatusHistory(from_status=None, to_status=OrderStatus.CREATED)],
        )
        db.add(order)
        db.commit()
    except Exception:
        db.rollback()
        try:
            catalog.release(stock_items)
        except UpstreamError:
            # Остатки не вернулись: оставляем след в логах для ручного разбора
            logger.error("stock release failed", extra={"fields": {"items": stock_items}})
        raise

    logger.info(
        "order created",
        extra={"fields": {"order_id": str(order.id), "total": str(order.total_amount)}},
    )
    return order


@router.get("/orders", response_model=Page[OrderOut])
def list_orders(
    db: DbSession,
    user: CurrentUser,
    status: OrderStatus | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    """Заказы текущего покупателя, новые сверху."""
    stmt = select(Order).where(Order.buyer_id == user)
    if status is not None:
        stmt = stmt.where(Order.status == status)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    orders = db.scalars(
        stmt.order_by(Order.created_at.desc(), Order.id).limit(limit).offset(offset)
    ).all()
    return Page(items=orders, total=total, limit=limit, offset=offset)


@router.get("/orders/{order_id}", response_model=OrderOut)
def get_order(order_id: uuid.UUID, db: DbSession, user: CurrentUser):
    return _own_order(db, order_id, user)


@router.get("/orders/{order_id}/history", response_model=list[HistoryOut])
def get_order_history(order_id: uuid.UUID, db: DbSession, user: CurrentUser):
    return _own_order(db, order_id, user).history


@router.patch("/orders/{order_id}/status", response_model=OrderOut)
def change_status(
    order_id: uuid.UUID, body: StatusUpdate, db: DbSession, user: CurrentUser, catalog: Catalog
):
    # Блокировка строки: два параллельных PATCH не проведут два перехода из одного статуса
    order = db.get(Order, order_id, with_for_update=True)
    if order is None:
        raise HTTPException(404, "Заказ не найден")
    if body.status in BUYER_ONLY and order.buyer_id != user:
        raise HTTPException(403, "Оплатить или отменить заказ может только покупатель")
    if body.status not in TRANSITIONS[order.status]:
        raise HTTPException(
            409, f"Нельзя перевести заказ из статуса {order.status} в {body.status}"
        )

    if body.status == OrderStatus.CANCELLED:
        # Сначала возвращаем остатки: если catalog недоступен, заказ не меняется
        catalog.release(_stock_items(order))

    order.history.append(OrderStatusHistory(from_status=order.status, to_status=body.status))
    order.status = body.status
    db.commit()
    logger.info(
        "order status changed",
        extra={"fields": {"order_id": str(order.id), "status": str(order.status)}},
    )
    return order


@internal.get("/orders/{order_id}", response_model=OrderOut)
def internal_get_order(order_id: uuid.UUID, db: DbSession):
    """Заказ любого покупателя (reviews проверяет подтверждённую покупку)."""
    order = db.get(Order, order_id)
    if order is None:
        raise HTTPException(404, "Заказ не найден")
    return order
