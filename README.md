# Календарь звонков

[![hexlet-check](https://github.com/Spring-Silver-Bird/ai-for-developers-project-387/actions/workflows/hexlet-check.yml/badge.svg)](https://github.com/Spring-Silver-Bird/ai-for-developers-project-387/actions)
[![ci](https://github.com/Spring-Silver-Bird/ai-for-developers-project-387/actions/workflows/ci.yml/badge.svg)](https://github.com/Spring-Silver-Bird/ai-for-developers-project-387/actions/workflows/ci.yml)

Сервис бронирования звонков. Django-бэкенд (JSON API) + отдельный фронтенд в `frontend/` на сгенерированном SDK.

Учебный проект Хекслета: https://ru.hexlet.io/programs/ai-for-developers
Как это должно работать: https://files.hexlet.app/a/2ipc5m

Работающее приложение из первого проекта: https://call-calendar-386.onrender.com
Если инстанс Render недоступен или спит, запустите локально: `cp .env.example .env && make install && make dev` (подробнее — в разделе «Установка»).

Проект продолжает «Календарь звонков» (этап 1) и встраивает работу агентов в GitHub: задачи и спецификации в Issues, реализация в pull request, независимое ревью другим агентом и аудит по расписанию. Правила и роли описаны в `AGENTS.md` и `docs/agents/workflow.md`.

Исходные материалы первого проекта:

- спецификация v1 — [python-project-386#8](https://github.com/Spring-Silver-Bird/python-project-386/issues/8);
- карта решений и границ — [python-project-386#2](https://github.com/Spring-Silver-Bird/python-project-386/issues/2);
- решения — `docs/adr/` (`0001`–`0008`);
- доменный словарь — `GLOSSARY.md`.

## Стек

- Django
- gunicorn
- psycopg2 (psycopg2-binary)
- python-dotenv
- whitenoise
- Docker + Docker Compose
- TypeSpec → OpenAPI → TS SDK + pydantic-модели
- pytest + pytest-django, Playwright, ruff, uv

## Установка

```bash
git clone https://github.com/Spring-Silver-Bird/ai-for-developers-project-387.git
cd ai-for-developers-project-387
cp .env.example .env
make install
make migrate
```

## Использование

Локально (бэкенд + фронтенд на `http://127.0.0.1:8000`):

```bash
make dev    # dev-сервер Django
make start  # prod-режим через gunicorn
```

Проверки:

```bash
make verify             # check + lint + test, покрытие >= 80%
make verify-generated   # generated-файлы воспроизводимы через make generate
make e2e                # сквозные браузерные сценарии (Playwright)
```

Отдельно: `make test`, `make lint`, `make check`, `make e2e`. Для `make generate` и `make verify-generated` нужен Node >= 22, для `make e2e` — Chromium (`make e2e-install`).

Docker (бэкенд + Postgres, фронт на `http://localhost:8000`):

```bash
cp .env.example .env
make docker-up
make docker-down
```

Если порт 8000 занят, укажите другой: `WEB_PORT=8001 make docker-up`.

## Контракт и генерация

Источник истины — TypeSpec в `contract/`. Сгенерированные файлы (`contract/openapi.yaml`, `contract/sdk/**`, `python_project_386/contract_gen/**`, `python_project_386/static/js/calendar-sdk.js`) руками не правятся:

```bash
make generate   # TypeSpec → OpenAPI → TS SDK + бандл → pydantic-модели
```

## Деплой на Render

В репозитории есть `render.yaml` (Docker, план free). В Render: **New → Blueprint**, выберите репозиторий и примените конфигурацию. Сервис соберётся из `Dockerfile`.

Данные календаря хранятся в памяти процесса, поэтому брони теряются при перезапуске и засыпании free-инстанса.

## Работа агентов

- `AGENTS.md` — правила проекта и инженерные ограничения.
- `REVIEW.md` — стандарт независимого ревью.
- `docs/agents/workflow.md` — роли субагентов, гейты и handoff.
- `docs/agents/issue-tracker.md` — работа с GitHub Issues.
- `docs/adr/` и `GLOSSARY.md` — архитектурные решения и доменный язык.

Issues — входная точка задач. Агент готовит PR, отдельный агент проводит ревью, решение о мерже остаётся за человеком. Аудит по расписанию создаёт задачу на новую находку без дублей.

Коммиты — Conventional Commits (`feat: ...`, `fix: ...`, `docs: ...`, `chore: ...`, `refactor: ...`, `test: ...`, `ci: ...`). После мержа в `main` `release-please` сам создаёт release-PR. Для этого добавьте секрет `RELEASE_PLEASE_TOKEN` (PAT); без него шаг релиза пропускается, а остальные проверки работают.

---

<details>
<summary>Автоматические тесты Хекслета</summary>

Тесты запускаются на каждый коммит. За запуск отвечает файл `.github/workflows/hexlet-check.yml` — не удаляйте и не переименовывайте ни его, ни репозиторий.

</details>

## О Хекслете

[Хекслет](https://ru.hexlet.io/) — школа программирования: авторские программы обучения с практикой, поддержкой наставников и реальными проектами, которые остаются в резюме. Этот репозиторий — один из таких проектов.
