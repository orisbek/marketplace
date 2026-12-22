# Marketplace Cloud (проект 7: маркетплейс с модерацией)

Production-grade инфраструктура в Yandex Cloud. Команда: 3 человека.

| Роль | Участник | Зона |
|---|---|---|
| 1. Cloud Architect / IaC / FinOps | Диас | `infra/`, `docs/finops.md` |
| 2. Backend / Serverless / AI | Санжар | `services/`, `functions/` |
| 3. DevOps / SRE | Тама | `k8s/`, `.github/`, `load-tests/` |

## Структура
```
infra/bootstrap        Terraform: бакет для state (локальный state, один раз)
infra/modules/         iam, vpc, k8s, db, storage, functions, alb, monitoring
infra/environments/    dev, prod, local (kind-стенд на ноутбуке)
backend/services/      catalog, orders, reviews (FastAPI + Alembic-миграции)
backend/functions/     Cloud Function moderation: SafeSearch
devops/k8s/            манифесты Kubernetes
.github/workflows/     CI/CD
devops/load-tests/     k6
devops/local/          локальный стенд в kind (бесплатная замена облака), см. devops/local/README.md
frontend/              React (Vite)
docs/                  API, схема БД, FinOps, лог использования ИИ
```

## Локальный запуск
```
docker compose up --build
```
Catalog: http://localhost:8001/docs, Orders: :8002/docs, Reviews: :8003/docs, PostgreSQL: localhost:5432 (mp/mp).
Схему создают миграции сервисов при старте, catalog загружает демо-данные. Начать с чистой БД: `docker compose down -v`.
API: [docs/api.md](docs/api.md), схема БД и миграции: [docs/db-schema.md](docs/db-schema.md).

Тесты сервиса (нужен Docker: PostgreSQL поднимается через testcontainers, либо задайте `TEST_DATABASE_URL`):
```
cd backend/services/catalog
pip install -r requirements-dev.txt
python -m pytest
```

## Правила
- Ветка на задачу (`feature/<роль>-<задача>`), PR в `main`, ревью от одного из двух остальных.
- Коммиты только в своей зоне.
- Секреты в репозиторий не коммитить. Значения идут в GitHub Secrets и K8s Secret.
- Имена ресурсов: `mp-<ресурс>-<env>`.
- Использование ИИ фиксируется в `docs/ai-log.md`.
