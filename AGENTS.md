# AGENTS.md

## 1. Назначение

Проект «Календарь звонков» — сервис бронирования звонков, бэкенд на Django.

Работа идёт по API-контракту: контракт — источник истины. Задача агента: не менять поведение без согласования с контрактом.

## 2. Технологии

- Django — бэкенд
- Docker + Docker Compose — запуск и сборка
- DRF (Django REST Framework) — только при необходимости, пока не установлен и не подключён
- БД не обязательна, допустимо хранение в памяти

## 3. Правила работы

- Сначала изучить контракт.
- Не придумывать новые эндпоинты без нужды.
- Не менять форматы запросов/ответов произвольно.
- Если меняется контракт — обновлять реализацию, и наоборот: изменения поведения отражать в контракте.

## 4. Доменные ограничения

- Слот — 30 минут.
- Окно записи — 14 дней от текущей даты.
- Нельзя создать две записи на одно и то же время. 
- Бронирование должно проверяться на сервере.

## 5. Структура репозитория

- Django-проект — `python_project_386/` (там `manage.py`); приложение — `python_project_386/python_project_386/` (`views.py`, `calendar_store.py`, `urls.py`, `settings.py`, `wsgi.py`); контрактные pydantic-модели — `contract_gen/`.
- Фронтенд — `frontend/` (`index.html`, `owner.html`, `app.css`, `common.js`, `app.js`, `owner.js`); данные получает только через API/SDK, сервер их в шаблон не подставляет.
- Контракт — TypeSpec: вход `contract/calendar.tsp`, части — в `contract/calendar/` (сущности, операции, ошибки); это источник истины. Генерация одной командой `make generate`: TypeSpec → `contract/openapi.yaml` → TS SDK (`contract/sdk/`) + бандл (`python_project_386/static/js/calendar-sdk.js`) + серверные типы (`python_project_386/contract_gen/`). Сгенерированное руками не правится. Если файла нет, уточнить у пользователя, не выдумывать эндпоинты.
- Тесты — `python_project_386/tests/` (pytest); сквозные браузерные — `e2e/` (Playwright Test: `playwright.config.ts`, `tests/`).
- Docker-файлы — `Dockerfile` и `docker-compose.yml` в корне репозитория.

## 6. Команды

Все команды выполняются из корня репозитория через `make` (используется `uv`):

- `make install` — установить зависимости (`uv sync`, создаёт `.venv` и `uv.lock`); перед запуском скопировать `.env.example` в `.env`
- `make migrate` — применить миграции Django (SQLite по умолчанию или Postgres из `.env`)
- `make dev` — запустить проект в dev-режиме (`runserver` на `127.0.0.1:8000`); `make start` — то же через `gunicorn`
- `make test` — прогнать тесты (`pytest --cov --cov-report=term --cov-fail-under=80`)
- `make lint` — `ruff check .` + `ruff format --check .`; `make check` — `manage.py check`
- `make contract` — сгенерировать `contract/openapi.yaml` из TypeSpec (требуется Node >= 22)
- `make generate` — вся цепочка: `contract` → TS SDK + бандл → серверные типы (pydantic)
- `make docker-build` — собрать Docker-образ; `make docker-up` — поднять бэкенд (+Postgres) в Docker; `make docker-down` — остановить
- `make e2e-install` — поставить зависимости e2e и браузер Chromium (`npm ci` + `playwright install`, требуется Node >= 22); `make e2e` — прогнать сквозные сценарии (сервер поднимает сам Playwright через `webServer`)
- Проверки после изменений: `make verify` (`check` + `lint` + `test`), `make verify-generated` (свежесть generated-файлов), `make verify-full` (всё + `e2e`); отдельно — `make test`, `make lint`, `make check`, `make e2e`
- Коммиты — только Conventional Commits (`feat: ...`, `fix: ...`, `docs: ...`, `chore: ...`, `refactor: ...`, `test: ...`, `ci: ...`): этого требует `release-please` — после мержа в `main` он сам создаёт release-PR

## 7. Что делать агенту

- Роли, гейты и handoff субагентов — `docs/agents/workflow.md`; стандарт ревью — `REVIEW.md`.
- Сначала читать контракт и существующий код.
- Потом вносить минимальные изменения.
- После изменений запускать проверки (`make verify`, при контрактных изменениях — `make verify-generated`).

## 8. Что не делать

- Не переписывать весь проект без причины.
- Не ломать совместимость с контрактом.
- Не убирать обязательные проверки бронирования.
- Не удалять, не менять и не переименовывать `.github/workflows/hexlet-check.yml` (Hexlet auto-tests) и не переименовывать репозиторий.
- Не коммитить `.idea/` (локальный шум).

## Agent skills

### Issue tracker

Issues live in GitHub Issues of `Spring-Silver-Bird/ai-for-developers-project-387`. See `docs/agents/issue-tracker.md`.

### Domain docs

Single-context layout (one `GLOSSARY.md` + `docs/adr/`). See `docs/agents/domain.md`.

### GitHub agent

- Требуется установленный GitHub App `opencode-agent` на репозитории.
- Команда в issue/PR: `/oc <задача>` или `/opencode <задача>`; запуск только для `OWNER`/`MEMBER`/`COLLABORATOR`, команды ботов игнорируются. Команда должна быть комментарием — тело нового issue события не создаёт и агент не запускает.
- Workflow: `.github/workflows/opencode.yml` (команда), `.github/workflows/review.yml` (ревью PR), `.github/workflows/spec.yml` (`/spec`), `.github/workflows/triage.yml` (автотриаж новых issue), `.github/workflows/audit.yml` (ежедневный аудит по расписанию и вручную).
- Модели: `opencode/deepseek-v4.1-flash-free` для команды, ревью, спеки, триажа и аудита; ключ — секрет `OPENCODE_API_KEY`.
- Аудит создаёт не более одного issue за запуск с меткой `needs-triage` и стабильным fingerprint в заголовке; повторный запуск с той же находкой не создаёт дубль. Инструкция агенту передаётся в `opencode run`; `bash`, `edit` и сеть у агента запрещены, а дедупликация и создание issue идут только через ограниченный инструмент `.opencode/tools/create_audit_issue.js`, запрещённый в `opencode.json` и разрешённый только в audit-job. Отчёты и вывод агента хранятся в artifact, а не в коммитах.
- `/spec` и `/spec publish` публикуют спецификацию и тикеты от `github-actions[bot]` (`GH_TOKEN` = `secrets.GITHUB_TOKEN`), поэтому их issue не запускают автотриаж; сам триаж слушает только `issues: [opened]` и пропускает `ready-for-agent`.
- Агенты `spec-writer` и `triage` живут в `.opencode/agent/`; `edit` и делегирование субагентам у них запрещены, bash ограничен нужными `gh`-командами. Там же `audit` для ежедневного аудита: только чтение репозитория и `create_audit_issue`, без shell и правок.
