# Implementation Roadmap

Work proceeds one task at a time with user approval between tasks.

## Phase 1 — Backend Foundation
- [x] **Task 1 — Project Scaffold & Core Setup** *(REVIEWED — PASS)*
  - Folder layout, `README.md`, `requirements.txt`, `.env.example`, `.gitignore`.
  - `app/core/config.py`, `app/core/logging.py`, `app/core/exceptions.py`, `app/main.py`, `GET /health`, and `tests/test_health.py`.

## Phase 2 — AI Service Integrations
- [x] **Task 2 — Sarvam AI STT Service (`app/services/stt/`)** *(REVIEWED — PASS)*
  - Async `STTProvider` interface, `SarvamSTTService` REST client (`saaras:v4`), and mocked tests.
- [x] **Task 3 — Modular LLM Service & Gemini Adapter (`app/services/llm/`)** *(REVIEWED — PASS)*
  - Async streaming `LLMProvider`, factory, `GeminiLLMService` (`google-genai` 3.x), support prompts, and mocked tests.
- [x] **Task 4 — Sarvam AI TTS Service (`app/services/tts/`)** *(REVIEWED — PASS)*
  - Async `TTSProvider` interface, `SarvamTTSService` REST client (`bulbul:v3`), input/codec validation, and mocked tests.
- [x] **Task 5 — In-Memory Session & Conversation Memory (`app/services/session/`, `app/schemas/session.py`)** *(REVIEWED — PASS)*
  - CRUD lifecycle, bounded history (`MAX_HISTORY_TURNS * 2` messages), sliding TTL, cleanup helper, and tests.

## Phase 3 — Voice Pipeline
- [x] **Task 6 — WebSocket Contract, Endpoint & Pipeline Orchestrator (`app/schemas/messages.py`, `app/api/ws/voice.py`, `app/orchestrator/voice_pipeline.py`)** *(REVIEWED — PASS)*
  - `STT -> LLM -> TTS` turn runner over `WS /ws/voice` with validated events and buffered audio input.
- [x] **Task 7 — Barge-In / User Interruption Handling** *(REVIEWED — PASS)*
  - Turn states, cancellable `asyncio.Task`s with `turn_id` guards, stale output suppression, and tests.
- [x] **Task 8 — Hardened Error Handling, Structured Logging & Tests** *(REVIEWED — PASS)*
  - `public_message` separation, secret redaction, shared provider error formatting, `session`/`turn`/`op`/`code` log fields, and tests. *(Per-stage latency metrics are not built yet.)*

## Phase 4 — Optional Provider & Live Validation
- [ ] **Task 9 — OpenAI LLM Adapter**
  - Add OpenAI adapter behind `LLMProvider` and `create_llm_provider()`.
- [x] **Task 10 — Live Integration Validation** *(PASS)*
  - Live Sarvam STT, Google Gemini (`gemini-3.5-flash-lite`), and Sarvam TTS integrations passed.

## Phase 5 — Web Frontend
- [x] **Task 11 — Frontend Setup & Core UI (`frontend/`)**
  - Next.js (App Router) + TypeScript + Tailwind CSS setup, WebSocket hook, call controls, status indicator, and language selector.
- [x] **Task 12 — Browser Voice Interaction & Backend Integration (`frontend/`)**
  - `MediaRecorder` capture, chunked `audio.input` upload, transcript & streamed reply display, REST `audio.output` playback, stop-on-interrupt, cleanup, and `node --test` audio tests.

## Phase 6 — Deployment & Portfolio Polish
- [~] **Task 13 — Deployment Readiness** *(Config ready — `docker build` & cloud deploy not performed)*
  - Non-root single-worker `Dockerfile`, `.dockerignore`, `docs/DEPLOYMENT.md`, and local production-config `/health` + WS handshake check.
- [x] **Task 14 — GitHub Portfolio Preparation** *(Done — committed and pushed to `main`)*
  - Updated `README.md` and docs, cleaned `.DS_Store`, updated `.gitignore`, organized supplied media in `docs/screenshots/`, committed (`da379a3`), and pushed to `origin/main`.
