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
infra/environments/    dev, prod
backend/services/      catalog, orders, reviews (FastAPI)
backend/db/init/       SQL-схема БД + тестовые данные
backend/functions/     Cloud Function moderation: SafeSearch
devops/k8s/            манифесты Kubernetes
.github/workflows/     CI/CD
devops/load-tests/     k6
frontend/              React (Vite)
docs/                  API, схема БД, FinOps, лог использования ИИ
```

## Локальный запуск
```
docker compose up --build
```
Catalog: http://localhost:8001/health, Orders: :8002, Reviews: :8003, PostgreSQL: localhost:5432 (mp/mp).
Схема применяется при первом старте, пересоздать: `docker compose down -v`. Описание схемы: [docs/db-schema.md](docs/db-schema.md).

## Правила
- Ветка на задачу (`feature/<роль>-<задача>`), PR в `main`, ревью от одного из двух остальных.
- Коммиты только в своей зоне.
- Секреты в репозиторий не коммитить. Значения идут в GitHub Secrets и K8s Secret.
- Имена ресурсов: `mp-<ресурс>-<env>`.
- Использование ИИ фиксируется в `docs/ai-log.md`.
