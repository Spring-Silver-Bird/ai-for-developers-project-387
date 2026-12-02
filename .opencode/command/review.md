---
description: Двухосевое ревью diff (Spec и Standards/Security).
agent: reviewer
model: opencode/deepseek-v4.1-flash-free
---

Проведи ревью diff от базы: $ARGUMENTS

Если база не указана, используй `main`. Проверь `git diff <base>...HEAD` и `git log <base>..HEAD --oneline`.

Найди issue/spec по ссылкам в commit messages или PR body. Прочитай `AGENTS.md`, `REVIEW.md`, `GLOSSARY.md`, релевантные ADR и контракт.

Проверь две независимые оси:

- Spec: acceptance criteria, scope creep, соответствие контракту.
- Standards/Security: `AGENTS.md`, ADR, generated-файлы, тесты, SDK-only frontend, секреты, `hexlet-check.yml`.

Каждый finding: severity, `path:line`, условие, impact, evidence. Если дефектов нет — скажи это явно. Ничего не редактируй, не коммить и не мержи.
