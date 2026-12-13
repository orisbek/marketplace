import threading
import uuid

AUTHOR = str(uuid.uuid4())
OTHER = str(uuid.uuid4())


def h(user: str) -> dict:
    return {"X-User-Id": user}


def post(client, product_id, body, user=AUTHOR):
    return client.post(f"/products/{product_id}/reviews", json=body, headers=h(user))


# --- создание ---


def test_create_review(client, fakes):
    catalog, _ = fakes
    pid = catalog.add()
    r = post(client, pid, {"rating": 5, "text": "  Отличные наушники  "})
    assert r.status_code == 201, r.text
    review = r.json()
    assert review["author_id"] == AUTHOR
    assert review["text"] == "Отличные наушники"
    assert review["status"] == "published"
    assert review["verified_purchase"] is False


def test_validation(client, fakes):
    catalog, _ = fakes
    pid = catalog.add()
    assert post(client, pid, {"rating": 0}).status_code == 422
    assert post(client, pid, {"rating": 6}).status_code == 422
    assert client.post(f"/products/{pid}/reviews", json={"rating": 5}).status_code == 401


def test_product_must_exist_and_be_sold(client, fakes):
    catalog, _ = fakes
    assert post(client, uuid.uuid4(), {"rating": 5}).status_code == 404
    assert post(client, catalog.add("draft"), {"rating": 5}).status_code == 404
    assert post(client, catalog.add("archived"), {"rating": 4}).status_code == 201


def test_catalog_down(client, fakes):
    catalog, _ = fakes
    pid = catalog.add()
    catalog.down = True
    r = post(client, pid, {"rating": 5})
    assert r.status_code == 503
    assert "catalog" in r.json()["detail"]


def test_one_review_per_product(client, fakes):
    catalog, _ = fakes
    pid = catalog.add()
    assert post(client, pid, {"rating": 5}).status_code == 201
    assert post(client, pid, {"rating": 1}).status_code == 409
    assert post(client, pid, {"rating": 3}, user=OTHER).status_code == 201


def test_parallel_duplicates_give_409_not_500(client, fakes):
    """Гонка двух одинаковых запросов: проверка в коде пройдёт у обоих, спасает UNIQUE."""
    catalog, _ = fakes
    pid = catalog.add()
    codes = []

    def send():
        codes.append(post(client, pid, {"rating": 5}).status_code)

    threads = [threading.Thread(target=send) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(codes) == [201, 409, 409, 409, 409]


# --- подтверждённая покупка ---


def test_verified_purchase(client, fakes):
    catalog, orders = fakes
    pid = catalog.add()
    oid = orders.add(AUTHOR, [pid], status="delivered")
    r = post(client, pid, {"rating": 5, "order_id": oid})
    assert r.status_code == 201
    assert r.json()["verified_purchase"] is True


def test_purchase_checks(client, fakes):
    catalog, orders = fakes
    pid = catalog.add()
    other_pid = catalog.add()

    cases = {
        "чужой заказ": orders.add(OTHER, [pid]),
        "не доставлен": orders.add(AUTHOR, [pid], status="shipped"),
        "другой товар": orders.add(AUTHOR, [other_pid]),
        "нет заказа": str(uuid.uuid4()),
    }
    for name, oid in cases.items():
        r = post(client, pid, {"rating": 5, "order_id": oid})
        assert r.status_code == 422, name


# --- выдача, рейтинг, скрытие ---


def test_list_and_rating(client, fakes):
    catalog, _ = fakes
    pid = catalog.add()
    for rating in (5, 4, 4, 1):
        assert post(client, pid, {"rating": rating}, user=str(uuid.uuid4())).status_code == 201
    post(client, catalog.add(), {"rating": 2})  # другой товар не влияет

    page = client.get(f"/products/{pid}/reviews", params={"limit": 3}).json()
    assert page["total"] == 4
    assert len(page["items"]) == 3

    rating = client.get(f"/products/{pid}/rating").json()
    assert rating["count"] == 4
    assert rating["average"] == 3.5
    assert rating["distribution"] == {"1": 1, "2": 0, "3": 0, "4": 2, "5": 1}


def test_rating_without_reviews(client, fakes):
    r = client.get(f"/products/{uuid.uuid4()}/rating").json()
    assert r["count"] == 0
    assert r["average"] is None


def test_hide_review(client, fakes):
    catalog, _ = fakes
    pid = catalog.add()
    review_id = post(client, pid, {"rating": 1}).json()["id"]
    post(client, pid, {"rating": 5}, user=OTHER)

    assert client.delete(f"/reviews/{review_id}", headers=h(OTHER)).status_code == 403
    assert client.delete(f"/reviews/{review_id}", headers=h(AUTHOR)).status_code == 204
    assert client.delete(f"/reviews/{review_id}", headers=h(AUTHOR)).status_code == 404

    assert client.get(f"/products/{pid}/reviews").json()["total"] == 1
    assert client.get(f"/products/{pid}/rating").json()["average"] == 5.0

    # новый отзыв автора публикует скрытый заново
    r = post(client, pid, {"rating": 4, "text": "Передумал"})
    assert r.status_code == 201
    assert r.json()["id"] == review_id
    assert client.get(f"/products/{pid}/rating").json()["average"] == 4.5
