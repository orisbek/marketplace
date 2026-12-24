"""Бизнес-логика catalog: категории, товары, фото, остатки.

Жизненный цикл товара:
    draft --publish--> pending_moderation --(Cloud Function)--> active | rejected
    любой --DELETE--> archived (мягкое удаление, заказы и отзывы остаются валидными)
Покупатели видят только active. Продавец видит свои товары в любом статусе.
"""

import uuid
from collections import defaultdict
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import storage
from app.core import CurrentUser, DbSession, OptionalUser, Page, logger, require_internal
from app.models import Category, ModerationStatus, Product, ProductImage, ProductStatus
from app.schemas import (
    ALLOWED_IMAGE_TYPES,
    CategoryIn,
    CategoryOut,
    ImageOut,
    InternalProductOut,
    ProductIn,
    ProductOut,
    ProductSort,
    ReservedItem,
    StockRequest,
    StockReserveOut,
    UploadUrlIn,
    UploadUrlOut,
)

MAX_IMAGES_PER_PRODUCT = 10

router = APIRouter()
internal = APIRouter(
    prefix="/internal", tags=["internal"], dependencies=[Depends(require_internal)]
)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _product_out(product: Product, viewer: uuid.UUID | None) -> ProductOut:
    out = ProductOut.model_validate(product)
    if viewer != product.seller_id:
        # Покупателю - только фото, прошедшие модерацию
        out.images = [i for i in out.images if i.moderation_status == ModerationStatus.APPROVED]
    for image in out.images:
        if image.moderation_status == ModerationStatus.APPROVED and image.processed_key:
            image.photo_url = storage.presign_get(image.processed_key)
    return out


def _visible_product(db: Session, product_id: uuid.UUID, viewer: uuid.UUID | None) -> Product:
    product = db.get(Product, product_id)
    if product is None or (product.status != ProductStatus.ACTIVE and product.seller_id != viewer):
        raise HTTPException(404, "Товар не найден")
    return product


def _own_product(
    db: Session, product_id: uuid.UUID, user: uuid.UUID, lock: bool = False
) -> Product:
    product = db.get(Product, product_id, with_for_update=lock)
    if product is None:
        raise HTTPException(404, "Товар не найден")
    if product.seller_id != user:
        raise HTTPException(403, "Товар принадлежит другому продавцу")
    return product


def _check_category(db: Session, category_id: uuid.UUID | None) -> None:
    if category_id is not None and db.get(Category, category_id) is None:
        raise HTTPException(422, "Категория не найдена")


# ---------------------------------------------------------------------------
# категории
# ---------------------------------------------------------------------------


@router.get("/categories", response_model=list[CategoryOut], tags=["categories"])
def list_categories(db: DbSession):
    return db.scalars(select(Category).order_by(Category.name)).all()


@router.post("/categories", response_model=CategoryOut, status_code=201, tags=["categories"])
def create_category(body: CategoryIn, db: DbSession, _: CurrentUser):
    _check_category(db, body.parent_id)
    category = Category(**body.model_dump())
    db.add(category)
    try:
        db.commit()
    except IntegrityError as e:
        raise HTTPException(409, f"Категория со slug '{body.slug}' уже есть") from e
    return category


# ---------------------------------------------------------------------------
# товары
# ---------------------------------------------------------------------------


@router.get("/products", response_model=Page[ProductOut], tags=["products"])
def list_products(
    db: DbSession,
    viewer: OptionalUser,
    category_id: uuid.UUID | None = None,
    seller_id: uuid.UUID | None = None,
    status: ProductStatus | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    min_price: Annotated[float | None, Query(ge=0)] = None,
    max_price: Annotated[float | None, Query(ge=0)] = None,
    sort: ProductSort = "new",
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    """Покупатели видят только active. Продавец со своим seller_id видит все свои статусы."""
    own = seller_id is not None and seller_id == viewer
    if status not in (None, ProductStatus.ACTIVE) and not own:
        raise HTTPException(403, "Фильтр по статусу доступен только для своих товаров")

    stmt = select(Product)
    if not own:
        stmt = stmt.where(Product.status == ProductStatus.ACTIVE)
    if status is not None:
        stmt = stmt.where(Product.status == status)
    if seller_id is not None:
        stmt = stmt.where(Product.seller_id == seller_id)
    if category_id is not None:
        stmt = stmt.where(Product.category_id == category_id)
    if q:
        pattern = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        stmt = stmt.where(Product.title.ilike(pattern, escape="\\"))
    if min_price is not None:
        stmt = stmt.where(Product.price >= min_price)
    if max_price is not None:
        stmt = stmt.where(Product.price <= max_price)

    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    order = {
        "new": (Product.created_at.desc(), Product.id),
        "price_asc": (Product.price.asc(), Product.id),
        "price_desc": (Product.price.desc(), Product.id),
    }[sort]
    products = db.scalars(stmt.order_by(*order).limit(limit).offset(offset)).all()
    return Page(
        items=[_product_out(p, viewer) for p in products], total=total, limit=limit, offset=offset
    )


@router.get("/products/{product_id}", response_model=ProductOut, tags=["products"])
def get_product(product_id: uuid.UUID, db: DbSession, viewer: OptionalUser):
    return _product_out(_visible_product(db, product_id, viewer), viewer)


@router.post("/products", response_model=ProductOut, status_code=201, tags=["products"])
def create_product(body: ProductIn, db: DbSession, user: CurrentUser):
    _check_category(db, body.category_id)
    product = Product(seller_id=user, status=ProductStatus.DRAFT, **body.model_dump())
    db.add(product)
    db.commit()
    logger.info("product created", extra={"fields": {"product_id": str(product.id)}})
    return _product_out(product, user)


@router.put("/products/{product_id}", response_model=ProductOut, tags=["products"])
def update_product(product_id: uuid.UUID, body: ProductIn, db: DbSession, user: CurrentUser):
    product = _own_product(db, product_id, user, lock=True)
    if product.status == ProductStatus.ARCHIVED:
        raise HTTPException(409, "Товар в архиве, сначала опубликуйте его снова")
    _check_category(db, body.category_id)
    for field, value in body.model_dump().items():
        setattr(product, field, value)
    db.commit()
    return _product_out(product, user)


@router.delete("/products/{product_id}", status_code=204, tags=["products"])
def archive_product(product_id: uuid.UUID, db: DbSession, user: CurrentUser):
    """Мягкое удаление: товар уходит в archived и пропадает из выдачи."""
    product = _own_product(db, product_id, user, lock=True)
    product.status = ProductStatus.ARCHIVED
    db.commit()
    return Response(status_code=204)


@router.post("/products/{product_id}/publish", response_model=ProductOut, tags=["products"])
def publish_product(product_id: uuid.UUID, db: DbSession, user: CurrentUser):
    """Отправить товар в продажу.

    Нужно хотя бы одно фото и ни одного отклонённого. Если все фото уже одобрены -
    товар сразу active, иначе pending_moderation (дальше решает Cloud Function).
    """
    product = _own_product(db, product_id, user, lock=True)
    if product.status == ProductStatus.ACTIVE:
        return _product_out(product, user)
    if not product.images:
        raise HTTPException(409, "Добавьте хотя бы одно фото товара")
    statuses = {i.moderation_status for i in product.images}
    if ModerationStatus.REJECTED in statuses:
        raise HTTPException(409, "Удалите фото, отклонённые модерацией")
    approved = statuses == {ModerationStatus.APPROVED}
    product.status = ProductStatus.ACTIVE if approved else ProductStatus.PENDING_MODERATION
    db.commit()
    return _product_out(product, user)


# ---------------------------------------------------------------------------
# фото
# ---------------------------------------------------------------------------


@router.post(
    "/products/{product_id}/upload-url",
    response_model=UploadUrlOut,
    status_code=201,
    tags=["images"],
)
def create_upload_url(product_id: uuid.UUID, body: UploadUrlIn, db: DbSession, user: CurrentUser):
    """Выдать presigned URL на загрузку фото в raw-uploads.

    Клиент делает PUT по upload_url с заголовком Content-Type. Загрузка в бакет
    запускает Cloud Function модерации.
    """
    product = _own_product(db, product_id, user, lock=True)
    if product.status == ProductStatus.ARCHIVED:
        raise HTTPException(409, "Товар в архиве")
    if len(product.images) >= MAX_IMAGES_PER_PRODUCT:
        raise HTTPException(409, f"У товара уже {MAX_IMAGES_PER_PRODUCT} фото")

    image_id = uuid.uuid4()
    raw_key = f"products/{product.id}/{image_id}.{ALLOWED_IMAGE_TYPES[body.content_type]}"
    try:
        url = storage.presign_put(raw_key, body.content_type)
    except storage.StorageNotConfigured as e:
        logger.error("object storage not configured", extra={"fields": {"error": str(e)}})
        raise HTTPException(503, "Загрузка фото временно недоступна") from e

    position = max((i.position for i in product.images), default=-1) + 1
    db.add(
        ProductImage(
            id=image_id,
            product_id=product.id,
            raw_key=raw_key,
            content_type=body.content_type,
            position=position,
        )
    )
    db.commit()
    return UploadUrlOut(
        image_id=image_id,
        raw_key=raw_key,
        upload_url=url,
        headers={"Content-Type": body.content_type},
        expires_in=storage.upload_url_ttl(),
    )


@router.get("/products/{product_id}/images/{image_id}", response_model=ImageOut, tags=["images"])
def get_image(product_id: uuid.UUID, image_id: uuid.UUID, db: DbSession, user: CurrentUser):
    """Статус модерации фото (для продавца)."""
    _own_product(db, product_id, user)
    image = db.get(ProductImage, image_id)
    if image is None or image.product_id != product_id:
        raise HTTPException(404, "Фото не найдено")
    return image


@router.delete("/products/{product_id}/images/{image_id}", status_code=204, tags=["images"])
def delete_image(product_id: uuid.UUID, image_id: uuid.UUID, db: DbSession, user: CurrentUser):
    product = _own_product(db, product_id, user, lock=True)
    image = next((i for i in product.images if i.id == image_id), None)
    if image is None:
        raise HTTPException(404, "Фото не найдено")
    remaining_approved = [
        i
        for i in product.images
        if i.id != image_id and i.moderation_status == ModerationStatus.APPROVED
    ]
    if product.status == ProductStatus.ACTIVE and not remaining_approved:
        raise HTTPException(409, "Нельзя удалить последнее одобренное фото активного товара")
    # Объект в raw-uploads удалит lifecycle-правило бакета
    product.images.remove(image)
    db.commit()
    return Response(status_code=204)


# ---------------------------------------------------------------------------
# внутренний API: orders резервирует остатки, reviews проверяет товар
# ---------------------------------------------------------------------------


def _merge(body: StockRequest) -> dict[uuid.UUID, int]:
    quantities: dict[uuid.UUID, int] = defaultdict(int)
    for item in body.items:
        quantities[item.product_id] += item.quantity
    return quantities


@internal.get("/products/{product_id}", response_model=InternalProductOut)
def internal_get_product(product_id: uuid.UUID, db: DbSession):
    """Товар в любом статусе (reviews проверяет, что товар существует и продавался)."""
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(404, "Товар не найден")
    return product


@internal.post("/stock/reserve", response_model=StockReserveOut)
def reserve_stock(body: StockRequest, db: DbSession):
    """Атомарно списать остатки по всем позициям заказа.

    Либо списываются все позиции, либо ни одной. Строки блокируются в порядке id,
    чтобы параллельные заказы не ловили deadlock.
    """
    quantities = _merge(body)
    products = db.scalars(
        select(Product).where(Product.id.in_(quantities)).order_by(Product.id).with_for_update()
    ).all()
    by_id = {p.id: p for p in products}

    for product_id, qty in quantities.items():
        product = by_id.get(product_id)
        if product is None:
            raise HTTPException(404, f"Товар {product_id} не найден")
        if product.status != ProductStatus.ACTIVE:
            raise HTTPException(409, f"Товар «{product.title}» сейчас не продаётся")
        if product.stock < qty:
            raise HTTPException(
                409, f"Недостаточно товара «{product.title}»: доступно {product.stock}"
            )

    reserved = []
    for product_id, qty in quantities.items():
        product = by_id[product_id]
        product.stock -= qty
        reserved.append(
            ReservedItem(
                product_id=product.id,
                title=product.title,
                unit_price=product.price,
                currency=product.currency,
                quantity=qty,
            )
        )
    db.commit()
    return StockReserveOut(items=reserved)


@internal.post("/stock/release", status_code=204)
def release_stock(body: StockRequest, db: DbSession):
    """Вернуть остатки (отмена заказа или откат неудачного создания)."""
    for product_id, qty in sorted(_merge(body).items()):
        db.execute(
            update(Product).where(Product.id == product_id).values(stock=Product.stock + qty)
        )
    db.commit()
    return Response(status_code=204)
