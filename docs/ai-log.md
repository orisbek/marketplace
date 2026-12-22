# Журнал использования ИИ (ПМУА 007-26)

| Дата | Участник | Инструмент | Цель | Этап проекта |
|---|---|---|---|---|
| 2026-12-13 | Санжар | Claude Code (Claude Opus 5.5) | Схема БД (SQL + ER-диаграмма), docker-compose для локального запуска | Неделя: каркас сервисов и БД |
| 2026-12-13 | Диас, Санжар | Claude Code (Claude Opus 5.5) | Бизнес-логика catalog/orders/reviews, миграции Alembic, REST между сервисами, тесты | Неделя: бизнес-логика сервисов |
| 2026-12-13 | Диас, Санжар | Claude Code (Claude Opus 5.5) | Cloud Function модерации фото (Vision moderation), тесты, проверка запроса к Vision API | Неделя: serverless и AI |
| 2026-12-13 | Диас, Тамирлан | Claude Code (Claude Opus 5.5) | Terraform: Object Storage (бакеты, ACL, lifecycle), Cloud Function и триггер, доступ функции к БД | Неделя: serverless и storage |
| 2026-12-13 | Диас, Тамирлан | Claude Code (Claude Opus 5.5) | Применение Object Storage и функции модерации в prod, проверка подключения функции к БД, обновление docs/infra.md | Неделя: serverless и storage |
| 2026-12-13 | Тамирлан | Claude Code (Claude Opus 5.5) | Манифесты k8s (kustomize base + overlays dev/prod), стадии build-push и deploy в CI | Неделя: k8s и CI/CD |
| 2026-12-22 | Диас | Claude Code (Claude Opus 5.5) | Локальный стенд в kind: CloudNativePG (primary + replica), MinIO, overlay local, скрипты up/down, проверка failover БД и presigned-загрузки | Неделя: локальный стенд вместо облака |
| 2026-12-22 | Диас | Claude Code (Claude Opus 5.5) | Модерация фото на локальном стенде: webhook MinIO -> сервис модерации, NudeNet вместо Vision, тесты, проверка сценариев approved/rejected и очереди повторов | Неделя: локальный стенд вместо облака |
| 2026-12-22 | Диас | Claude Code (Claude Opus 5.5) | Мониторинг на локальном стенде: метрики /metrics в сервисах, kube-prometheus-stack, Loki + Alloy, дашборд Marketplace, 4 алерта; проверка запросов дашборда, ERROR-логов и срабатывания HighHttp5xxRate | Неделя: мониторинг и логи |
| 2026-12-22 | Диас | Claude Code (Claude Opus 5.5) | Нагрузочный тест k6 для демонстрации HPA (load.js), исправлен smoke.js (/health закрыт на ALB), прогоны на локальном стенде | Неделя: нагрузочное тестирование |
| 2026-12-23 | Диас | Claude Code (Claude Opus 5.5) | Terraform для локального стенда (infra/environments/local: kind, CloudNativePG, MinIO, секреты, мониторинг), up.sh как обёртка, предзагрузка образов, проверка plan без изменений | Неделя: IaC локального стенда |
