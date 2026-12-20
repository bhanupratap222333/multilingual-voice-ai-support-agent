# AGENTS.md — Permanent Development Instructions

This file and the documents under `docs/` are the **single source of truth** for the **Multilingual Voice AI Customer Support Agent** project across all future sessions.

## Required Reading Before Any New Task

Before proposing edits or writing code, read:
1. `docs/STATUS.md` — current state, pending reviews, and exact next task.
2. `docs/DECISIONS.md` — approved technology choices and locked architectural constraints.
3. `docs/ARCHITECTURE.md` — module boundaries and target design.
4. `docs/PROJECT_SPEC.md` and `docs/ROADMAP.md` — when confirming feature scope or task order.

## Core Working Rules

- **Follow the approved architecture.** Place code in the designated modules defined in `docs/ARCHITECTURE.md`. Never change locked decisions in `docs/DECISIONS.md` without explicit user approval.
- **One task at a time.** Implement only the requested task. Never jump ahead or start the next task without explicit user approval.
- **Never skip planned features.** Keep stubs, interfaces, and incremental steps aligned with `docs/PROJECT_SPEC.md` and `docs/ROADMAP.md`.
- **Preserve working code.** Never modify unrelated working files or introduce unnecessary refactoring.
- **Keep code clean and minimal.** Use type hints, async streaming-ready service interfaces, and Pydantic validation. Never hardcode API keys or secrets.
- **Update `docs/STATUS.md` after every completed task.** Record changed scope, test results, review status, and the exact next task. Update other `docs/` files only when scope, architecture, roadmap, or approved decisions change.

## Human-Centric Code Quality

Apply these standards across backend, frontend, and integrations. Quality matters more than quantity; code should never look artificially complicated or AI-generated.

1. Write code like an experienced professional Python developer.
2. Keep code simple, readable, practical, and maintainable.
3. Avoid unnecessary comments; add them only when the logic is genuinely difficult to understand.
4. Never add comments that repeat what the code already says; explain *why*, not *what*.
5. Avoid excessive docstrings, decorative section banners, and lengthy explanations inside source files.
6. Use meaningful, natural variable, function, and class names.
7. Avoid unnecessary abstractions, wrappers, factories, and design patterns.
8. Do not over-engineer simple functionality.
9. Follow PEP 8 and standard Python conventions.
10. Use type hints where they improve clarity.
11. Handle errors properly without scattering unnecessary defensive code everywhere.
12. Keep functions focused and reasonably small.
13. Avoid duplicated logic.
14. Do not generate boilerplate just to make the project look enterprise-grade.
15. Ensure every file has a clear purpose.
16. Write tests for real functionality and important edge cases, not meaningless test counts.

## Development Efficiency Rules

- Do not repeat completed work.
- Do not run full project audits after every task.
- Run only relevant tests once after implementation; fix failures and re-run only what failed or changed.
- Avoid unnecessary explanations and repeated code dumps.
- Reuse approved decisions from `docs/DECISIONS.md` instead of re-asking settled questions.
- Keep documentation concise, accurate, and complete; edit only relevant sections when progress changes.

## Security & Configuration Rules

- Load all credentials strictly from environment variables via `app/core/config.py` (`SecretStr`).
- Never commit `.env` files, API keys, tokens, or raw audio containing sensitive data.
- Keep startup safe when optional external API keys are unset during local development.
