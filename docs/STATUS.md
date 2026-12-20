# Project Status

_Last updated: 2026-12-20_

## Current State
- **Backend (Tasks 1–8):** `REVIEWED (PASS)` — 59 mocked tests passing.
- **Live integration (Task 10):** Passed — Sarvam STT, Gemini (`gemini-3.5-flash-lite`), and Sarvam TTS live integrations have passed.
- **Frontend (Tasks 11–12):** Implemented — displays transcripts and plays assistant audio.
- **Deployment config (Task 13):** Implemented (`Dockerfile`, `.dockerignore`, `docs/DEPLOYMENT.md`). Actual cloud deployment and local `docker build` have **not** been performed.
- **Portfolio cleanup (Task 14):** Docs, `.gitignore`, `.DS_Store` cleanup, and supplied media in `docs/screenshots/` updated. Git repository/remote publishing is pending (see below).
- **Not started:** Task 9 (OpenAI adapter).

## Task Summary

| Task | Status | Notes |
|------|--------|-------|
| 1. Scaffold & core (`config`, `logging`, `exceptions`, `/health`) | `REVIEWED (PASS)` | Review fix removed `root_logger.handlers.clear()` in `logging.py`. |
| 2. Sarvam AI STT (`app/services/stt/`) | `REVIEWED (PASS)` | REST `saaras:v4`, max 30s audio; renamed `confidence` → `language_probability`. |
| 3. LLM interface & Gemini (`app/services/llm/`) | `REVIEWED (PASS)` | `google-genai` `3.12.0`, `HttpOptions.timeout` in ms, `CancelledError` unswallowed, `x-goog-api-key` header only. |
| 4. Sarvam AI TTS (`app/services/tts/`) | `REVIEWED (PASS)` | REST `bulbul:v3` (`shubh`, `22050` Hz, `wav`), validates 2,500-char limit, codecs, `opus` rate, `pace` (`0.5`–`2.0`). |
| 5. In-memory sessions (`app/schemas/session.py`, `app/services/session/`) | `REVIEWED (PASS)` | `asyncio.Lock`, deep-copy snapshots, sliding TTL, `MAX_HISTORY_TURNS * 2` message cap, `SessionError` (`400`/`404`/`409`). |
| 6. WebSocket contract & pipeline (`messages.py`, `voice_pipeline.py`, `voice.py`) | `REVIEWED (PASS)` | Buffers `audio.input` until `is_final=true` (10 MB cap), streams LLM text deltas, sends complete REST TTS audio, deletes session on disconnect. |
| 7. Barge-in / interruption | `REVIEWED (PASS)` | Cancellable `asyncio.Task` per turn, `turn_id` generation guard, `send_lock`, `interrupt` + new-utterance barge-in, consistent history per stage. |
| 8. Error hardening & logging context | `REVIEWED (PASS)` | `public_message` separation, secret redaction, shared error-detail helper, `session`/`turn`/`op`/`code` log fields. |
| 9. OpenAI LLM adapter | Pending (not started) | Deferred. |
| 10. Live integration validation | **PASS** | Live Sarvam STT, Gemini (`gemini-3.5-flash-lite`), and Sarvam TTS integration passed. |
| 11. Frontend setup & core UI (`frontend/`) | Implemented | Next.js 15, TypeScript, Tailwind CSS v4 (`D-15`), WS hook, status/language/call controls. |
| 12. Browser voice & transcript (`frontend/`) | Implemented | `MediaRecorder` (29s cap), 256 KB chunked `audio.input`, transcript view, `<audio>` playback, cleanup, `audio.test.ts`. |
| 13. Deployment readiness | Config ready | Non-root single-worker `Dockerfile`, `.dockerignore`, `docs/DEPLOYMENT.md` (`D-16`); cloud deploy not performed. |
| 14. Portfolio cleanup & README | Cleaned up | `README.md`, docs, `.gitignore`, and `docs/screenshots/` updated; Git remote not configured yet. |

## Test & Check Results
- **Backend suite (`.venv/bin/pytest -v`):** 59 passed (mocked providers).
- **Frontend audio tests (`node --test frontend/tests/audio.test.ts`):** 4 passed.
- **Frontend `typecheck` (`tsc --noEmit`):** passed.
- **Frontend `build` (`next build`):** passed.
- **Production-config local check (`APP_ENV=production DEBUG=false` via `TestClient`):** `GET /health` (`200`), `WS /ws/voice` handshake, and disconnect cleanup (`404`) passed.
- **Live provider validation:** Sarvam STT, Google Gemini (`gemini-3.5-flash-lite`), and Sarvam TTS passed live.
- **Not run:** `docker build` (Docker CLI unavailable locally) and actual cloud deployment.

## Known Limitations
- Transport is turn-based REST STT (30s max) and REST TTS (2,500 chars max) over a WebSocket-controlled pipeline. Audio input is buffered until `is_final=true` (10 MB backend cap, 29s browser auto-stop); this is not continuous real-time audio streaming.
- Sessions are in-memory only (`--workers 1` required in deployment) and deleted on disconnect (no reconnect/resume). `cleanup_expired()` is not scheduled on a background loop.
- Raw telephony codecs (`linear16`, `mulaw`, `alaw`) cannot play in `<audio>` and are rejected with an error message.
- Only Gemini is implemented behind `LLMProvider`; `LLM_PROVIDER=openai` raises `ConfigurationError`.
- Minor log quirk: `app.api.ws.voice` logs `turn=-` on turn-level `AppError` because `VoicePipeline.process_turn()` resets `turn_id_var` before raising back to `run_turn()`.
- `app/utils/audio.py` is an empty placeholder, `llm_provider` config matching is case-sensitive, STT/LLM/TTS latency metrics are not implemented, `eslint` is not installed in `frontend/`, and 2 transitive `npm install` advisories (1 moderate, 1 high) remain unforced.

## Next Step
Initialize Git, add the GitHub remote, commit and push the cleaned repository. Cloud deployment and Task 9 (OpenAI adapter) remain optional future work.
