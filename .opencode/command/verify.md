---
description: Независимо прогнать все гейты и вернуть evidence.
agent: verifier
model: opencode/deepseek-v4.1-flash-free
---

Проверь текущее состояние проекта: $ARGUMENTS

Выполни гейты по порядку и зафиксируй exit code и ключевые строки:

1. `make check`
2. `make lint`
3. `make test` (coverage >= 80)
4. `make verify-generated`
5. `make e2e` — если менялся frontend или пользовательское поведение
6. `make docker-build` — если менялись Docker/деплой
7. `git status --short`

Проверь, что generated-файлы не поправлены руками, доменные проверки не ослаблены, frontend не использует `fetch`/`XHR`, в diff нет секретов, `hexlet-check.yml` не изменён.

Верни отчёт в формате `STATUS / GATES / EVIDENCE / RISKS / BLOCKERS`. Ничего не исправляй.
