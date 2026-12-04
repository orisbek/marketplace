# API-контракты (заполняет Роль 2, до дня 2)

## Catalog (:8001)
- GET /health
- GET /products, GET /products/{id}, POST /products, PUT /products/{id}, DELETE /products/{id}
- POST /products/{id}/upload-url  (presigned URL для фото в raw-uploads)

## Orders (:8002)
- GET /health
- GET /orders, GET /orders/{id}, POST /orders, PATCH /orders/{id}/status

## Reviews (:8003)
- GET /health
- GET /products/{id}/reviews, POST /products/{id}/reviews

## Переменные окружения (общие)
| Имя | Описание |
|---|---|
| DATABASE_URL | postgresql+psycopg://user:pass@host:5432/db |
| SERVICE_NAME | имя сервиса для логов |
| CATALOG_URL / ORDERS_URL / REVIEWS_URL | адреса соседних сервисов |
