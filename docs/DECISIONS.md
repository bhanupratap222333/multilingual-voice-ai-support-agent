# Design Decisions

Approved decisions live here. Do not change a row without explicit approval; mark superseded rows with the date and reason instead of deleting them.

| ID | Decision | Why |
|----|----------|-----|
| D-01 | Python + FastAPI + Uvicorn | Good async support, native WebSockets, strong typing, low boilerplate. |
| D-02 | WebSockets for voice turns | Bidirectional channel for audio payloads, transcripts, text deltas, and interrupt events. |
| D-03 | Sarvam AI for STT and TTS | Direct support for Hindi and major Indian languages. |
| D-04 | Google Gemini as the first LLM adapter | Primary provider for initial development (`LLM_PROVIDER=gemini`). |
| D-05 | Abstract `LLMProvider` + factory | Keeps orchestration independent so OpenAI can be added without pipeline changes. |
| D-06 | Async, streaming-ready interfaces | Supports incremental text output and clean `asyncio` cancellation for barge-in. |
| D-07 | Pydantic v2 & `pydantic-settings` | Strict event validation and env-based config with `SecretStr` masking. |
| D-08 | In-memory session store initially | Keeps local setup simple with no Redis or database; isolated behind `InMemorySessionManager` so shared storage can replace it later. |
| D-09 | No Docker, Kubernetes, or heavy infra during feature work | Keep focus on working voice features first; container config was added only in Phase 6 (`D-16`). |
| D-10 | Backend first, web frontend later | Validate the API and WebSocket contract before building the browser client. |
| D-11 | No hardcoded secrets; safe startup without keys | Supports local testing without paid calls and safe public hosting on GitHub. |
| D-12 | Modular layout under `app/` and `tests/` | Separates `core`, `api` (`routes`/`ws`), `schemas`, `services`, `orchestrator`, and `utils`. |
| D-13 | Minimal implementation, one task at a time | Prevents unnecessary abstractions and scope creep. |
| D-14 | `AGENTS.md` + `docs/` as single source of truth | Keeps requirements, architecture, and status consistent across sessions. |
| D-15 | Next.js (App Router) + TypeScript + Tailwind CSS (`frontend/`) | Matches the backend WebSocket contract with minimal dependencies (no extra UI/icon libraries). |
| D-16 | Single-container backend host + Vercel for `frontend/` | Matches `--workers 1` in-memory sessions (`D-08`) without introducing Redis or orchestration overhead. |
