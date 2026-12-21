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
- решения — `docs/adr/` (`0001`–`0010`);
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

Страница владельца — `/owner/`; вход — `/owner/login/`. В dev/CI используется учётка из `.env.example`: `owner` / `owner-dev-password` (переопределяется `OWNER_USERNAME`/`OWNER_PASSWORD`). Гость видит свои записи в разделе «Мои записи» по сохранённому в браузере `guestToken` (`localStorage`); очистка хранилища или рестарт сервера (брони в памяти) скрывает старые записи.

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

На свежем раннере `actions/checkout` забирает `.agents/skills` и `docs/agents/`, поэтому скиллы первого проекта и настройки GitHub Issues доступны агенту без дополнительной подготовки.

### Агент в GitHub

Используется стандартный GitHub App [`opencode-agent`](https://github.com/apps/opencode-agent), установленный на репозиторий, и пять workflow на OpenCode:

- `.github/workflows/opencode.yml` — агент по команде в issue или PR.
  - События: `issue_comment` и `pull_request_review_comment`, только `types: [created]`.
  - Команды: `/oc <задача>` или `/opencode <задача>`.
  - Команда публикуется **комментарием** к issue или к строке PR: событие `issue_comment`/`pull_request_review_comment` создаётся только комментарием. Текст в теле нового issue не запускает workflow — создайте issue, затем напишите команду отдельным комментарием.
  - Запуск разрешён только `OWNER`/`MEMBER`/`COLLABORATOR`; команды ботов игнорируются, поэтому недоверенные пользователи и форки не получают секреты.
  - Модель: `opencode/deepseek-v4.1-flash-free`. Ключ — секрет `OPENCODE_API_KEY`.
  - Результат: ответ в issue/PR и прогон в Actions; ветка и PR создаются от владельца через `AGENT_GITHUB_TOKEN` (fine-grained PAT): `opencode github run` получает его в `GITHUB_TOKEN` и `USE_GITHUB_TOKEN: "true"` (флаг `--token` у CLI включает mock-режим и требует `--event`, поэтому не используется). Перед запуском агента шаги `Configure git identity` (после checkout) и `Configure git push credentials` (непосредственно перед `Run OpenCode`) задают `user.name`/`user.email` владельца и `http.https://github.com/.extraheader` с PAT — в режиме `USE_GITHUB_TOKEN` CLI не настраивает git сам, без этого падают commit/push; PAT попадает в `.git/config` только после установки зависимостей и CLI. `RELEASE_PLEASE_TOKEN` агенту не передаётся.
  - Установка CLI: из GitHub release `v1.19.6` (`https://github.com/anomalyco/opencode/releases/download/v${VERSION}/opencode-linux-x64.tar.gz` в `~/.opencode/bin`, с проверкой `SHA256`); установщик `opencode.ai/install` учитывает `VERSION`, но пакет 1.19.x больше не доступен в его npm-реестре, а latest переключился на несовместимый OpenCode 2.x без команды `github`. Запуск — `opencode github run` с `MODEL`, `MENTIONS: /opencode,/oc` и `SHARE: "false"`.
  - Окружение: Python 3.12, `uv`, Node 22; перед запуском агента ставятся зависимости, применяются миграции и ставится Chromium (`npm ci`, `npx playwright install --with-deps chromium`), чтобы субагенты могли гонять `make test` и `make e2e`.
  - Лимит запусков: перед вызовом модели шаг `Check run limit` считает по Actions API (`actions: read`) прошлые не-skipped запуски `opencode.yml` с тем же `run-name: opencode <issue|PR>` (текущий запуск исключается). После 3 запусков модели не вызывается: в issue/PR публикуется комментарий `limit_exhausted` с последним SHA и ссылкой на лог. Ошибки запуска маркируются комментарием с причиной `timeout` (внутренний таймаут 25 минут), `agent_failed` или `infra`.
  - Таймауты и параллельность: `timeout-minutes: 30` и внутренний `timeout 1500s`; `concurrency` — `opencode-<repo>-<issue|PR>`, `cancel-in-progress: false` (новый запуск не отменяет предыдущий).
  - Права: `contents: read`, `actions: read`, `issues: write`, `pull-requests: write` (нужны для подсчёта лимита и комментариев `limit_exhausted`/ошибок; модель ходит в GitHub через `GITHUB_TOKEN` = `AGENT_GITHUB_TOKEN`).
  - В `opencode.json` `permission.external_directory: deny`, чтобы субагент не зависал в CI на запросе разрешения доступа вне репозитория.
- `.github/workflows/review.yml` — независимое ревью PR через OpenCode CLI.
  - Событие: `pull_request` (`opened`, `synchronize`, `reopened`, `ready_for_review`).
  - Запускается только для PR из этого же репозитория от владельца или `opencode-agent[bot]`.
  - Модель: `opencode/deepseek-v4.1-flash-free`. Ключ — секрет `OPENCODE_API_KEY`.
  - Результат: комментарий с ревью в PR.
  - Установка CLI: из GitHub release `v1.19.6` (тот же архив `opencode-linux-x64.tar.gz` с проверкой `SHA256`); запуск — `opencode run` с `--model opencode/deepseek-v4.1-flash-free` и `--agent plan`.
  - Лимиты: `timeout-minutes: 20` и внутренний `timeout 840s`; `concurrency` — `opencode-review-<PR>`, `cancel-in-progress: true` (новый запуск отменяет предыдущий).
  - Права: `contents`/`issues`/`actions`/`checks`/`statuses` — read, `pull-requests: write` (публикация комментария); `id-token: write` не нужен.
- `.github/workflows/triage.yml` — автотриаж входящих issue через OpenCode CLI.
  - Событие: `issues`, только `types: [opened]`.
  - Инструкция агенту лежит в тексте запроса `opencode run`; запуск под агентом `triage` из `.opencode/agent/`: `edit` и делегирование субагентам запрещены.
  - Запускается только для `OWNER`/`MEMBER`/`COLLABORATOR`, команды ботов игнорируются; `concurrency` — по номеру issue.
  - Есть таймаут; issue с меткой `ready-for-agent` пропускается. Подготовленные тикеты не разбираются повторно, потому что issue, созданные `github-actions[bot]` через `GITHUB_TOKEN`, не порождают событий `issues`.
  - `gh api` и `gh issue edit` напрямую недоступны — только через `.opencode/bin/issue-ops`.
  - Модель: `opencode/deepseek-v4.1-flash-free`. Ключ — секрет `OPENCODE_API_KEY`.
  - Права: `issues: write`; токен — `GH_TOKEN` из `secrets.GITHUB_TOKEN`.
- `.github/workflows/spec.yml` — публикация спецификации по команде `/spec` через OpenCode CLI.
  - Событие: `issue_comment` (`types: [created]`), только issue; команда `/spec` или `/spec publish` первой строкой; запуск только для `OWNER`/`MEMBER`/`COLLABORATOR`, не для ботов.
  - `/spec` публикует спецификацию отдельным issue с меткой `ready-for-agent` и предлагает список тикетов; `/spec publish` создаёт согласованные тикеты как sub-issue с нативными зависимостями.
  - Спецификация и тикеты реализуются только после комментария согласования в исходном обращении.
  - Запуск под агентом `spec-writer` из `.opencode/agent/`: `edit` и делегирование субагентам запрещены; `gh api` и `gh issue edit` напрямую недоступны — только через `.opencode/bin/issue-ops`.
  - Есть таймаут; `concurrency` — по номеру issue; права `issues: write`, токен — `GH_TOKEN` из `secrets.GITHUB_TOKEN`.
  - Модель: `opencode/deepseek-v4.1-flash-free`. Ключ — секрет `OPENCODE_API_KEY`.
- `.github/workflows/audit.yml` — ежедневный аудит репозитория агентом через OpenCode CLI.
  - События: `schedule` (`17 6 * * *`, раз в сутки) и `workflow_dispatch` (ручной запуск из `main`); у ручного запуска есть необязательный input `training` для учебной задачи.
  - Инструкция агенту передаётся в тексте запроса `opencode run`; запуск под агентом `audit` из `.opencode/agent/audit.md`: агент только читает репозиторий и проверяет ограниченный чек-лист. Единственный инструмент с побочным эффектом — `.opencode/tools/create_audit_issue.js`, который принимает fingerprint, короткий заголовок и тело отчёта.
  - До запуска агента workflow собирает `audit-input.txt`: SHA и строки с `event_type_id` из четырёх файлов контракта, реализации и тестов бронирования. Это исходные данные для проверки, а не готовый вывод; агент должен сверить находку с полным кодом и контрактом. Если файл недоступен или нужные строки отсутствуют, сбор фиксирует `DATA_UNAVAILABLE` с причиной и агент не запускается: это не означает, что проблема исправлена.
  - Находка получает fingerprint `audit-<rule-id>-<path-slug>` и отдельный `finding_id` конкретной проблемы. Инструмент ищет совпадение по идентификатору проблемы, а не только по файлу: разные проблемы в одном файле не смешиваются. Для старых #45 и #47 предусмотрено явное сопоставление; неизвестное совпадение старого формата требует проверки человеком.
  - Для закрытой находки инструмент проверяет событие закрытия в GitHub: если issue закрыт смерженным PR, а его merge-коммит содержится в проверяемом SHA, создаётся issue о повторном появлении со ссылками на прежнее issue, PR и запуск. При неподтверждённом исправлении возвращается `needs_review` без создания новой задачи. Повторно открытая задача по той же находке возвращается без дубля. Внутри процесса параллельные вызовы запрещены, а запуски workflow ограничены `concurrency`.
  - При отсутствии находок отчёт содержит `RESULT: NO_FINDINGS`; ручной запуск с `training=true` создаёт отдельное issue с явной пометкой `TRAINING ONLY`.
  - При `NO_FINDINGS` или `DATA_UNAVAILABLE` успешный workflow сохраняет результат и ссылку на запуск в [журнале аудита #41](https://github.com/Spring-Silver-Bird/ai-for-developers-project-387/issues/41). Повтор `NO_FINDINGS` на том же SHA и повтор `DATA_UNAVAILABLE` с той же причиной не создают одинаковый комментарий. Для другого репозитория номер журнала нужно явно задать переменной `AUDIT_JOURNAL_ISSUE`; номер основного проекта там не используется по умолчанию.
  - `concurrency` — `audit-<repo>`, `cancel-in-progress: false`; `timeout-minutes: 20` и внутренний `timeout 900s`.
  - Права: `contents: read`, `issues: write`, `pull-requests: read` (проверка закрывшего PR); токен — `GH_TOKEN` из `secrets.GITHUB_TOKEN`; `OPENCODE_PERMISSION` полностью запрещает `bash`, `edit`, субагентов, сеть и вопросы — обойти ограничения через shell или `gh api` нельзя. Инструмент `create_audit_issue` запрещён по умолчанию в `opencode.json` и разрешён только в audit-job.
  - Исходные данные `audit-input.txt`, их статус `audit-input-status.json`, отчёт `audit-report.md`, полный JSON-вывод `audit-output.jsonl`, логи, проверенный `audit-validation.json` и `metadata.txt` сохраняются в `$RUNNER_TEMP` и загружаются artifact `audit-report-<run-id>`, в репозиторий не коммитятся. Отчёт проверяется против статуса исходных данных и фактического результата инструмента: `REGRESSION` допустим только при подтверждённом ответе инструмента, а ошибки и неполные данные не становятся `NO_FINDINGS`. При `needs_review` отчёт содержит непустое поле `REASON` с объяснением необходимости проверки человеком. При отсутствии данных `audit-output.jsonl` пуст, поскольку агент не запускался.
  - Модель: `opencode/deepseek-v4.1-flash-free`. Ключ — секрет `OPENCODE_API_KEY`.

`opencode.yml` не использует OIDC: `opencode github run` работает с `USE_GITHUB_TOKEN: "true"` и `GITHUB_TOKEN` = `AGENT_GITHUB_TOKEN` (fine-grained PAT владельца), поэтому `id-token: write` не нужен. Служебный `secrets.GITHUB_TOKEN` используется только для подсчёта лимита и комментариев (`contents: read`, `actions: read`, `issues: write`, `pull-requests: write`). У `review.yml` `pull-requests: write` нужен для публикации ревью. В `opencode.yml` и `review.yml` `checkout` идёт с `persist-credentials: false`; у `review.yml` `timeout-minutes: 20` (внутренний `timeout 840s`), у `opencode.yml` — `30` (внутренний `timeout 1500s`).

Issues — входная точка задач. Агент готовит PR, отдельный агент проводит ревью, решение о мерже остаётся за человеком.

Коммиты — Conventional Commits (`feat: ...`, `fix: ...`, `docs: ...`, `chore: ...`, `refactor: ...`, `test: ...`, `ci: ...`). После мержа в `main` `release-please` сам создаёт release-PR. Для этого добавьте секрет `RELEASE_PLEASE_TOKEN` (PAT); без него шаг релиза пропускается, а остальные проверки работают.

#### Результаты аудита

- [Ручной запуск 50512690062](https://github.com/Spring-Silver-Bird/ai-for-developers-project-387/actions/runs/50512690062) из `main` завершился успешно с `RESULT: FINDINGS`. Агент создал отдельное [issue #47](https://github.com/Spring-Silver-Bird/ai-for-developers-project-387/issues/47) о некорректном `event_type_id` при своём типе встречи. Находки #47 и #45 исправлены и закрыты после слияния [PR #56](https://github.com/Spring-Silver-Bird/ai-for-developers-project-387/pull/56).
- [Ручной запуск 50516659822](https://github.com/Spring-Silver-Bird/ai-for-developers-project-387/actions/runs/50516659822) завершился успешно на том же коммите `52179ec948d7eea047a988aae7a595507a7ff219` и с идентичным `audit-input.txt`, но агент выбрал другую находку: `event_type_id: null` в Booking. Он указал `ISSUE: existing #45` и не создал новый issue для неё. [Issue #45](https://github.com/Spring-Silver-Bird/ai-for-developers-project-387/issues/45) с тем же fingerprint был создан [предыдущим запуском по расписанию](https://github.com/Spring-Silver-Bird/ai-for-developers-project-387/actions/runs/50487005150) на другом коммите. Повтор находки #47 отдельно не проверен: одинаковый вход не гарантирует выбор моделью одной и той же находки.
- Оба ручных запуска сохранили `audit-input.txt`, `audit-report.md`, `audit-output.jsonl`, логи и метаданные в artifact соответствующего запуска; их срок хранения — 30 дней. Постоянные описания находок и ссылки на исходные прогоны находятся в issue #45 и #47. Публикация `NO_FINDINGS` в журнал #41 этими запусками не проверялась.

#### Учебная проверка регрессии — TRAINING ONLY

Проверка проведена в отдельном приватном репозитории [calendar-audit-sandbox](https://github.com/Spring-Silver-Bird/calendar-audit-sandbox); ссылки доступны только имеющим доступ к песочнице. Учебный сценарий не описывает дефект приложения. В песочнице аудит запускается только вручную, расписание отсутствует.

- [Запуск 50664596386](https://github.com/Spring-Silver-Bird/calendar-audit-sandbox/actions/runs/50664596386) создал учебный [issue #3](https://github.com/Spring-Silver-Bird/calendar-audit-sandbox/issues/3); его закрыл смерженный учебный [PR #4](https://github.com/Spring-Silver-Bird/calendar-audit-sandbox/pull/4).
- [Запуск 50666376180](https://github.com/Spring-Silver-Bird/calendar-audit-sandbox/actions/runs/50666376180) вернул `REGRESSION` и создал учебный [issue #5](https://github.com/Spring-Silver-Bird/calendar-audit-sandbox/issues/5) со ссылками на #3, PR #4, запуск и проверенный SHA. [Повтор 50667009203](https://github.com/Spring-Silver-Bird/calendar-audit-sandbox/actions/runs/50667009203) вернул `existing` #5, не создав дубль.
- [Запуск 50668930586](https://github.com/Spring-Silver-Bird/calendar-audit-sandbox/actions/runs/50668930586) на отдельной учебной ветке с неполным входом вернул `DATA_UNAVAILABLE` с причиной, `TRAINING ONLY` и `agent_executed=false`; результат записан в [учебный журнал #1](https://github.com/Spring-Silver-Bird/calendar-audit-sandbox/issues/1). Учебная ветка не мержится.

#### Личные выводы

Сначала я ожидала, что успешный статус GitHub Actions означает завершение всего сценария. Но первый агент нашёл проблему и не создал issue, потому что работал в режиме планирования. Мы настроили отдельного агента и стали проверять не только статус запуска, но и его отчёт.

Ещё я заметила, что повторный запуск с теми же данными может выбрать другую находку. Поэтому для проверки дедупликации важно сравнивать fingerprint и номер issue, а не только входные данные.

---

<details>
<summary>Автоматические тесты Хекслета</summary>

Тесты запускаются на каждый коммит. За запуск отвечает файл `.github/workflows/hexlet-check.yml` — не удаляйте и не переименовывайте ни его, ни репозиторий.

</details>

## О Хекслете

[Хекслет](https://ru.hexlet.io/) — школа программирования: авторские программы обучения с практикой, поддержкой наставников и реальными проектами, которые остаются в резюме. Этот репозиторий — один из таких проектов.
