---
description: Подготовить commit/PR после PASS и review. Коммит — только по явной просьбе.
agent: lead
model: opencode/deepseek-v4.1-flash-free
---

Подготовь завершение работы: $ARGUMENTS

Предусловия:

- `verifier` вернул `PASS`;
- `reviewer` не нашёл blocker-дефектов;
- `git status` не содержит `.env`, `.idea`, секретов и случайных файлов.

Сделай:

1. Покажи краткий итог изменений и evidence гейтов.
2. Предложи Conventional Commit message: `feat: ...`, `fix: ...`, `docs: ...`, `chore: ...`, `refactor: ...`, `test: ...` или `ci: ...`.
3. Подготовь PR body: что/почему, ссылка на issue/spec, контракт/ADR, список гейтов и evidence, риски.
4. Не коммить, не пуш и не создавай PR, пока пользователь явно не попросит.
5. Если пользователь попросил commit/PR — стейджи только намеренные файлы и проверь `git diff --cached` перед коммитом.
