---
description: Прочитать issue/spec и составить план работ с ролями и гейтами.
agent: lead
model: opencode/deepseek-v4.1-flash-free
---

Проведи intake для задачи: $ARGUMENTS

1. Прочитай `AGENTS.md`, `REVIEW.md`, `GLOSSARY.md`, `docs/agents/workflow.md`.
2. Если задача — issue, прочитай его через `gh issue view` и найди acceptance criteria.
3. Прочитай `contract/calendar.tsp`, `contract/calendar/*.tsp` и релевантные `docs/adr/*.md`.
4. Определи, нужно ли менять контракт, ADR или GLOSSARY.
5. Составь план: задачи, владельцы, порядок, гейты, риски, открытые вопросы.
6. Не редактируй файлы. Если spec/acceptance criteria нет — остановись и запроси их.
