import uuid

import pytest
from sqlalchemy import text

from app.core import get_engine

SELLER = str(uuid.uuid4())
OTHER = str(uuid.uuid4())


def h(user: str) -> dict:
    return {"X-User-Id": user}


def new_product(client, user=SELLER, **overrides) -> dict:
    body = {"title": "Наушники", "price": "24990.00", "stock": 5} | overrides
    r = client.post("/products", json=body, headers=h(user))
    assert r.status_code == 201, r.text
    return r.json()


def set_image_status(image_id: str, status: str) -> None:
    """Имитация Cloud Function модерации."""
    with get_engine().begin() as conn:
        conn.execute(
            text("UPDATE catalog.product_images SET moderation_status = :s WHERE id = :id"),
            {"s": status, "id": image_id},
        )


@pytest.fixture
def s3(monkeypatch):
    monkeypatch.setenv("S3_RAW_BUCKET", "mp-raw-uploads-test")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "test-key")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "test-secret")


def add_image(client, product_id: str, user=SELLER) -> dict:
    r = client.post(
        f"/products/{product_id}/upload-url", json={"content_type": "image/jpeg"}, headers=h(user)
    )
    assert r.status_code == 201, r.text
    return r.json()


# --- категории ---


def test_categories(client):
    r = client.post(
        "/categories", json={"name": "Электроника", "slug": "electronics"}, headers=h(SELLER)
    )
    assert r.status_code == 201
    parent = r.json()["id"]

    r = client.post(
        "/categories",
        json={"name": "Наушники", "slug": "headphones", "parent_id": parent},
        headers=h(SELLER),
    )
    assert r.status_code == 201
    assert r.json()["parent_id"] == parent

    dup = client.post("/categories", json={"name": "x", "slug": "electronics"}, headers=h(SELLER))
    assert dup.status_code == 409

    assert [c["slug"] for c in client.get("/categories").json()] == ["headphones", "electronics"]


def test_product_with_unknown_category(client):
    r = client.post(
        "/products",
        json={"title": "x", "price": "1", "category_id": str(uuid.uuid4())},
        headers=h(SELLER),
    )
    assert r.status_code == 422


# --- создание и видимость ---


def test_create_requires_user(client):
    assert client.post("/products", json={"title": "x", "price": "1"}).status_code == 401


def test_validation(client):
    r = client.post("/products", json={"title": " ", "price": "-1"}, headers=h(SELLER))
    assert r.status_code == 422


def test_draft_visible_only_to_owner(client):
    p = new_product(client)
    assert p["status"] == "draft"
    assert p["seller_id"] == SELLER

    assert client.get(f"/products/{p['id']}").status_code == 404
    assert client.get(f"/products/{p['id']}", headers=h(OTHER)).status_code == 404
    assert client.get(f"/products/{p['id']}", headers=h(SELLER)).status_code == 200

    assert client.get("/products").json()["total"] == 0
    own = client.get("/products", params={"seller_id": SELLER}, headers=h(SELLER)).json()
    assert own["total"] == 1


def test_status_filter_only_for_own(client):
    r = client.get("/products", params={"status": "draft"})
    assert r.status_code == 403


def test_update_and_ownership(client):
    p = new_product(client)
    body = {"title": "Наушники Pro", "price": "29990", "stock": 3}

    assert client.put(f"/products/{p['id']}", json=body, headers=h(OTHER)).status_code == 403

    r = client.put(f"/products/{p['id']}", json=body, headers=h(SELLER))
    assert r.status_code == 200
    data = r.json()
    assert data["title"] == "Наушники Pro"
    assert data["price"] == "29990.00"
    assert data["updated_at"] >= p["updated_at"]


def test_archive(client):
    p = new_product(client)
    assert client.delete(f"/products/{p['id']}", headers=h(OTHER)).status_code == 403
    assert client.delete(f"/products/{p['id']}", headers=h(SELLER)).status_code == 204

    r = client.get(f"/products/{p['id']}", headers=h(SELLER))
    assert r.json()["status"] == "archived"
    put = client.put(f"/products/{p['id']}", json={"title": "x", "price": "1"}, headers=h(SELLER))
    assert put.status_code == 409


# --- фото и публикация ---


def test_upload_url_without_storage(client, monkeypatch):
    monkeypatch.delenv("S3_RAW_BUCKET", raising=False)
    p = new_product(client)
    r = client.post(
        f"/products/{p['id']}/upload-url", json={"content_type": "image/jpeg"}, headers=h(SELLER)
    )
    assert r.status_code == 503


def test_upload_url(client, s3):
    p = new_product(client)
    up = add_image(client, p["id"])

    assert up["raw_key"] == f"products/{p['id']}/{up['image_id']}.jpg"
    assert up["method"] == "PUT"
    assert up["headers"] == {"Content-Type": "image/jpeg"}
    assert "mp-raw-uploads-test" in up["upload_url"]
    assert "X-Amz-Signature=" in up["upload_url"]

    bad = client.post(
        f"/products/{p['id']}/upload-url", json={"content_type": "image/gif"}, headers=h(SELLER)
    )
    assert bad.status_code == 422

    other = client.post(
        f"/products/{p['id']}/upload-url", json={"content_type": "image/png"}, headers=h(OTHER)
    )
    assert other.status_code == 403

    img = client.get(f"/products/{p['id']}/images/{up['image_id']}", headers=h(SELLER))
    assert img.json()["moderation_status"] == "pending"


def test_publish_flow(client, s3):
    p = new_product(client)

    # без фото публиковать нельзя
    assert client.post(f"/products/{p['id']}/publish", headers=h(SELLER)).status_code == 409

    img1 = add_image(client, p["id"])
    img2 = add_image(client, p["id"])

    # фото ещё на модерации -> pending_moderation, покупателям не виден
    r = client.post(f"/products/{p['id']}/publish", headers=h(SELLER))
    assert r.json()["status"] == "pending_moderation"
    assert client.get(f"/products/{p['id']}").status_code == 404

    # одно фото отклонено -> публиковать нельзя, пока не удалим
    set_image_status(img1["image_id"], "approved")
    set_image_status(img2["image_id"], "rejected")
    assert client.post(f"/products/{p['id']}/publish", headers=h(SELLER)).status_code == 409

    path = f"/products/{p['id']}/images/{img2['image_id']}"
    assert client.delete(path, headers=h(SELLER)).status_code == 204

    r = client.post(f"/products/{p['id']}/publish", headers=h(SELLER))
    assert r.json()["status"] == "active"

    # покупатель видит товар и только одобренные фото
    add_image(client, p["id"])  # новое фото, ещё pending
    public = client.get(f"/products/{p['id']}").json()
    assert [i["id"] for i in public["images"]] == [img1["image_id"]]
    own = client.get(f"/products/{p['id']}", headers=h(SELLER)).json()
    assert len(own["images"]) == 2

    # последнее одобренное фото активного товара удалить нельзя
    path = f"/products/{p['id']}/images/{img1['image_id']}"
    assert client.delete(path, headers=h(SELLER)).status_code == 409


# --- поиск и пагинация ---


def make_active(client, title: str, price: str) -> dict:
    p = new_product(client, title=title, price=price)
    with get_engine().begin() as conn:
        conn.execute(
            text("UPDATE catalog.products SET status = 'active' WHERE id = :id"), {"id": p["id"]}
        )
    return p


def test_search_filters_and_pagination(client):
    make_active(client, "Наушники беспроводные", "20000")
    make_active(client, "Наушники проводные", "5000")
    make_active(client, "Футболка 100%", "3000")
    new_product(client, title="Наушники-черновик")  # draft, в выдаче нет

    r = client.get("/products", params={"q": "наушники", "sort": "price_asc"}).json()
    assert r["total"] == 2
    assert [p["title"] for p in r["items"]] == ["Наушники проводные", "Наушники беспроводные"]

    r = client.get("/products", params={"min_price": 4000, "max_price": 10000}).json()
    assert [p["title"] for p in r["items"]] == ["Наушники проводные"]

    # % в запросе ищется буквально, а не как шаблон
    assert client.get("/products", params={"q": "100%"}).json()["total"] == 1
    assert client.get("/products", params={"q": "%"}).json()["total"] == 1

    page = client.get("/products", params={"limit": 2, "offset": 2, "sort": "price_desc"}).json()
    assert page["total"] == 3
    assert [p["title"] for p in page["items"]] == ["Футболка 100%"]
