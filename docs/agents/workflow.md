# Agent workflow

Как устроена работа субагентов в проекте «Календарь звонков».

## Роли

| Агент | Режим | Ответственность | Может менять |
|---|---|---|---|
| `lead` | primary | intake, план, делегирование, гейты | ничего |
| `contract-designer` | subagent | TypeSpec, ADR, GLOSSARY, генерация | контракт и доменные документы |
| `test-author` | subagent | red-first тесты, contract-conformance, e2e | тесты |
| `backend-implementer` | subagent | Django views/store | `python_project_386/python_project_386/**` |
| `frontend-implementer` | subagent | UI на vanilla JS через SDK | `frontend/**` |
| `verifier` | subagent | независимый прогон гейтов | ничего |
| `reviewer` | subagent | Spec + Standards/Security review | ничего |

`lead` — единственный агент с правом вызывать других субагентов (`task`). Остальные работают в своём слое и возвращают отчёт.

## Матрица владения

| Путь | Владелец |
|---|---|
| `contract/calendar*.tsp`, `contract/calendar/**`, `docs/adr/**`, `GLOSSARY.md` | `contract-designer` |
| `python_project_386/tests/**`, `e2e/tests/**` | `test-author` |
| `python_project_386/python_project_386/**` | `backend-implementer` |
| `frontend/**` | `frontend-implementer` |
| `contract/openapi.yaml`, `contract/sdk/**`, `python_project_386/contract_gen/**`, `python_project_386/static/js/calendar-sdk.js` | generated: никто не правит вручную |

Если изменение нужно вне своего слоя — вернуть задачу `lead`, а не трогать чужой файл.

## Пайплайн

```text
intake
  -> contract (если меняется API)
  -> red tests
  -> implementation
  -> verify
  -> review
  -> ship (commit/PR)
  -> CI / release-please
```

### G0. Intake — `lead`

- Прочитать `AGENTS.md`, `REVIEW.md`, `GLOSSARY.md`, контракт, ADR, issue/spec.
- Зафиксировать acceptance criteria, затронутые файлы, нужен ли contract change.
- Составить план: задачи, владельцы, порядок, гейты, риски.
- Остановиться, если spec нет или есть конфликт с ADR/контрактом.

### G1. Contract — `contract-designer`

- Обновить TypeSpec, при необходимости ADR и GLOSSARY.
- `make generate`.
- `uv run pytest python_project_386/tests/test_contract.py -q`.
- Не править generated руками.

### G2. Red — `test-author`

- Написать падающие тесты на публичных seam'ах.
- Ожидаемые значения — из spec/contract/ADR.
- Не менять production-код.
- Вернуть, какие тесты падают и почему это ожидаемо.

### G3. Green — `backend-implementer` / `frontend-implementer`

- Внести минимальные изменения в свой слой.
- Backend: targeted pytest, затем `make test`, `make check`, `make lint`.
- Frontend: `make e2e`; при необходимости `make test`.
- Не менять тесты, контракт и generated.

### G4. Verify — `verifier`

```bash
make check
make lint
make test
make verify-generated
make e2e        # если менялся frontend/поведение
git status --short
```

Вернуть `PASS | FAIL | BLOCKED` с exit code, coverage, ключевыми строками и списком расхождений. Ничего не исправлять.

### G5. Review — `reviewer`

- Ось Spec: acceptance criteria, scope creep, контракт.
- Ось Standards/Security: `AGENTS.md`, ADR, generated, тесты, SDK-only frontend, секреты, `hexlet-check.yml`.
- Findings: severity, `path:line`, условие, impact, evidence.
- Явно писать, если подтверждённых дефектов нет.

### G6. Ship — `lead` + пользователь

- Только после `verifier: PASS` и `reviewer: без blocker`.
- Conventional Commit и PR body со ссылкой на issue/spec и evidence.
- Коммит — только по явной просьбе пользователя.
- Не коммитить `.env`, `.idea`, секреты и ручные правки generated.
- CI: `gh pr checks`, `gh run view`; не поллить, сообщать pending.

## Защита ветки `main`

- Прямые пуши в `main` запрещены, включая владельца: только PR, затем squash merge.
- Обязательные проверки — job'ы `ci`: `test`, `lint`, `generate`, `e2e`. PR не мержится, пока они не зелёные.
- `review` (OpenCode PR Review) обязательной проверкой не является: ревью публикуется комментарием и не блокирует мерж.
- Правило включено через API branch protection; снять его может только владелец репозитория в Settings → Rules/Branches.

## Формат handoff

Каждый субагент возвращает:

```text
SCOPE:
CHANGES: файлы
COMMANDS: команда -> exit code
EVIDENCE: ключевые строки
RISKS:
NEXT:
```

`lead` не пересказывает весь контекст, а передаёт следующему агенту ссылки: файлы, issue, diff, отчёты.

## Команды

| Команда | Агент | Назначение |
|---|---|---|
| `/intake <issue>` | `lead` | Прочитать issue/spec и составить план |
| `/verify` | `verifier` | Прогнать гейты и вернуть evidence |
| `/review <base>` | `reviewer` | Двухосевое ревью diff |
| `/ship` | `lead` | Подготовить commit/PR body после PASS |
| `/spec` | `spec-writer` | Опубликовать spec отдельным issue и предложить список тикетов |
| `/spec publish` | `spec-writer` | Создать согласованные тикеты с зависимостями |
| `issues: opened` | `triage` | Автотриаж входящего обращения: категория, статус, вопросы |

`/spec` и `/spec publish` выполняет workflow `spec.yml` от `GH_TOKEN` = `secrets.GITHUB_TOKEN`, поэтому созданные им issue принадлежат `github-actions[bot]` и не порождают события `issues`. Автотриаж (`triage.yml`) слушает только `issues: [opened]`, отбрасывает ботов и issue с меткой `ready-for-agent`.

## Параллельность

- Можно параллельно: read-only проверки и ревью, если они не делят контекст.
- Нельзя параллельно: backend/frontend/test-author на пересекающихся тестах или файлах.
- При сомнении — последовательно. Для маленького проекта это дешевле, чем разрешать конфликты.

## Окружение

- `make generate` требует Node >= 22.
- `make e2e` требует Chromium (`make e2e-install`).
- Если `.env` содержит `POSTGRES_HOST=db`, а Postgres не запущен, `make test` упадёт на подключении к `db`. Это не дефект кода: для SQLite используйте `POSTGRES_HOST= DATABASE_URL= make verify`, для Postgres — `make docker-up`.
- Если окружение не готово, `verifier` возвращает `BLOCKED` с точной причиной, а не пропускает гейт молча.

## Эскалация

- Нет spec/acceptance criteria — `lead` останавливается и спрашивает пользователя.
- Нужно изменить контракт или ADR — `lead` сначала запускает `contract-designer`, затем просит подтверждение пользователя.
- Нужен файл вне своего слоя — вернуть задачу `lead`.
- `verifier` FAIL — `lead` направляет владельцу изменения; `verifier` не исправляет.
- Конфликт review с ADR — `NEEDS DISCUSSION`, а не тихое переопределение.
- Спека и тикеты не реализуются, пока в исходном issue нет комментария согласования со ссылками на spec и тикеты.
