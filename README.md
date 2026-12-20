# Multilingual Voice AI Customer Support Agent

Web-based voice support app for Hindi and 11 other Indian languages. The backend uses FastAPI and WebSockets with Sarvam AI for speech-to-text and text-to-speech, and Google Gemini behind a swappable LLM interface. The frontend is a Next.js app that records voice turns, displays transcripts, and plays back synthesized assistant audio.

**Current state:** Backend (Tasks 1–8), frontend (Tasks 11–12), and deployment config (Task 13) are implemented. Live Sarvam STT, Gemini (`gemini-3.5-flash-lite`), and Sarvam TTS integrations have passed. Cloud deployment has not been performed yet.

## Screenshots & Demo

### Main Interface
![Main UI](docs/screenshots/main-ui.png)

### Language Selector (12 Indian Languages)
![Language Selector](docs/screenshots/language-selector.png)

### Demo Walkthrough
- [Watch visual walkthrough (`docs/screenshots/voice-demo.mov`)](docs/screenshots/voice-demo.mov) — screen recording showing the UI and turn flow visually (no recorded audio track claimed).

## What It Does

- Supports 12 BCP-47 Indian locales (`hi-IN`, `en-IN`, `bn-IN`, `ta-IN`, `te-IN`, `mr-IN`, `gu-IN`, `kn-IN`, `ml-IN`, `pa-IN`, `od-IN`, `as-IN`), plus `"unknown"` auto-detection on Sarvam STT.
- Records a user utterance in the browser (up to 29s), sends it over WebSocket to FastAPI, transcribes it with Sarvam (`saaras:v4`), streams text deltas from Gemini (`gemini-3.5-flash-lite`), synthesizes speech with Sarvam (`bulbul:v3`), and plays the audio back in the browser.
- Keeps LLM calls behind an abstract `LLMProvider` interface (`app/services/llm/base.py`) and factory (`create_llm_provider`), so an OpenAI adapter can be plugged in later without changing the pipeline.
- Stores conversation history in memory per session (`InMemorySessionManager`) with an `asyncio.Lock`, sliding TTL expiry, deep-copied snapshots, and a bounded turn window (`MAX_HISTORY_TURNS * 2` messages).
- Handles barge-in by running each turn in a cancellable `asyncio.Task` guarded by a `turn_id` counter and send lock. Both the `interrupt` button and starting a new utterance cancel the active turn, drop stale text/audio, and stop browser playback immediately.
- Separates secret-redacted internal diagnostics from client-facing `public_message` strings, and attaches `session`, `turn`, `op`, and `code` fields to logs via `contextvars`.
- Loads all secrets from environment variables (`SecretStr`) and still boots cleanly when API keys are blank.

## How Audio Flows

```text
Browser (Next.js + MediaRecorder)
   │  1. Record utterance (max 29s) → chunked base64 audio.input (is_final)
   ▼
FastAPI WebSocket  —  WS /ws/voice  (app/api/ws/voice.py)
   │  2. Buffer chunks until is_final=true (10 MB cap)
   ▼
VoicePipeline  (app/orchestrator/voice_pipeline.py)
   ├── 3. Sarvam AI STT      — REST POST /speech-to-text (saaras:v4, max 30s)
   ├── 4. Session Manager    — Save user message, load bounded history
   ├── 5. Google Gemini LLM  — google-genai 3.x async stream (text deltas)
   ├── 6. Session Manager    — Save assistant message
   └── 7. Sarvam AI TTS      — REST POST /text-to-speech (bulbul:v3, max 2,500 chars)
   │
   ▼
Browser (<audio> playback)
   └── 8. Decode base64 audio.output & play; stop on interrupt or disconnect
```

Transport is **turn-based REST STT/TTS over a WebSocket-controlled pipeline**, not continuous real-time audio streaming. Audio is buffered until the user stops speaking (`is_final=true`) before transcription starts, and TTS returns a single base64-encoded audio payload. Gemini text deltas stream incrementally to the transcript as they are generated.

## Tech Stack

| Layer | Technology |
|-------|------------|
| Backend | Python 3.12, FastAPI, Uvicorn (`uvicorn[standard]`), WebSockets |
| Config & Validation | Pydantic v2, `pydantic-settings` (`SecretStr`) |
| Speech (STT & TTS) | Sarvam AI REST APIs via `httpx` |
| LLM | Google Gemini via `google-genai` 3.x (OpenAI planned) |
| Sessions | In-memory dict with `asyncio.Lock` (no Redis or database) |
| Frontend | Next.js 15 (App Router), React 19, TypeScript, Tailwind CSS v4 |
| Deployment Config | Single-worker non-root `Dockerfile`, Vercel-ready `frontend/` |
| Testing | `pytest` (backend), `node --test` (frontend audio helpers) |

## Project Structure

```text
.
├── AGENTS.md                        # Working rules for AI coding sessions
├── Dockerfile                       # Single-worker non-root backend image
├── .dockerignore
├── .env.example                     # Backend env template (placeholders only)
├── requirements.txt
├── README.md
├── docs/
│   ├── PROJECT_SPEC.md              # Scope and requirements
│   ├── ARCHITECTURE.md              # System design and module layout
│   ├── ROADMAP.md                   # Ordered 14-task plan
│   ├── DECISIONS.md                 # Recorded design decisions (D-01 to D-16)
│   ├── DEPLOYMENT.md                # Hosting and prod verification notes
│   ├── STATUS.md                    # Current state, test results, limitations
│   └── screenshots/                 # main-ui.png, language-selector.png, voice-demo.mov
├── app/
│   ├── main.py                      # App factory, lifespan, HTTP AppError handler
│   ├── core/
│   │   ├── config.py                # Pydantic Settings from .env
│   │   ├── exceptions.py            # AppError classes, public_message, redaction
│   │   └── logging.py               # Stdout formatter + session/turn/op/code fields
│   ├── api/
│   │   ├── routes/health.py         # GET /health
│   │   └── ws/voice.py              # WS /ws/voice, buffering, barge-in tasks
│   ├── schemas/
│   │   ├── messages.py              # WebSocket event schemas
│   │   └── session.py               # SessionMessage and SessionData models
│   ├── services/
│   │   ├── stt/                     # STTProvider interface + SarvamSTTService
│   │   ├── llm/                     # LLMProvider, factory, GeminiLLMService, prompts
│   │   ├── tts/                     # TTSProvider interface + SarvamTTSService
│   │   └── session/                 # InMemorySessionManager
│   ├── orchestrator/
│   │   └── voice_pipeline.py        # STT → LLM → TTS turn runner
│   └── utils/                       # Reserved empty package
├── tests/
│   ├── test_error_handling.py
│   ├── test_health.py
│   ├── test_llm.py
│   ├── test_session.py
│   ├── test_stt.py
│   ├── test_tts.py
│   └── test_voice_pipeline.py
└── frontend/
    ├── .env.example
    ├── package.json
    ├── next.config.ts
    ├── tsconfig.json
    ├── src/
    │   ├── app/                     # layout.tsx, page.tsx, globals.css
    │   ├── components/              # VoiceConsole, TranscriptView, CallControls,
    │   │                            # ConnectionStatus, LanguageSelector
    │   ├── hooks/
    │   │   └── useVoiceConnection.ts
    │   ├── lib/                     # audio.ts, languages.ts
    │   └── types/voice.ts           # Mirrors app/schemas/messages.py
    └── tests/audio.test.ts
```

## Setup

Prerequisites: Python 3.12, Node.js (v22+ recommended; tested on v26.14.0), and `npm`. API keys are only needed for live calls; startup and mocked tests work without them.

Backend:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Add your `SARVAM_API_KEY` and `GEMINI_API_KEY` to `.env`, and set `GEMINI_MODEL=gemini-3.5-flash-lite` (or another enabled model for your key). Never commit `.env`.

Frontend:

```bash
npm --prefix frontend install
cp frontend/.env.example frontend/.env.local
```

## Environment Variables

Backend (`.env`):

| Variable | Default / Template | Notes |
|----------|--------------------|-------|
| `APP_NAME` | `"Multilingual Voice AI Customer Support Agent"` | Service title |
| `APP_ENV` | `development` | `development`, `staging`, `production`, or `test` |
| `DEBUG` | `false` | FastAPI debug flag |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`, or `CRITICAL` |
| `HOST` | `0.0.0.0` | Bind host |
| `PORT` | `8000` | Bind port |
| `SARVAM_API_KEY` | *(empty)* | Sent in `api-subscription-key` header |
| `SARVAM_BASE_URL` | `https://api.sarvam.ai` | Sarvam REST base URL |
| `LLM_PROVIDER` | `gemini` | Only `gemini` is implemented; `openai` raises `ConfigurationError` |
| `GEMINI_API_KEY` | *(empty)* | Google Gemini key |
| `GEMINI_MODEL` | `gemini-2.0-flash` | Currently configured locally as `gemini-3.5-flash-lite` |
| `OPENAI_API_KEY` | *(empty)* | Unused placeholder for Task 9 |
| `OPENAI_MODEL` | `gpt-4o-mini` | Unused placeholder for Task 9 |
| `DEFAULT_LANGUAGE` | `hi-IN` | Default BCP-47 locale |
| `SESSION_TTL_SECONDS` | `1800` | Sliding idle expiry in seconds |
| `MAX_HISTORY_TURNS` | `20` | Max user+assistant turns kept (`MAX_HISTORY_TURNS * 2` messages) |

Frontend (`frontend/.env.local`):

| Variable | Default | Notes |
|----------|---------|-------|
| `NEXT_PUBLIC_WS_URL` | `ws://127.0.0.1:8000/ws/voice` | Use `wss://` when deployed |

## Running Locally

Start the backend:

```bash
source .venv/bin/activate
uvicorn app.main:app --reload
```

Check `GET /health` (returns service metadata and boolean `sarvam_configured` / `llm_configured` flags, never keys):

```bash
curl http://127.0.0.1:8000/health
```

Start the frontend in another terminal:

```bash
npm --prefix frontend run dev
```

Open `http://localhost:3000`, click **Start Session**, pick a language, click **Speak**, and click **Stop & Send**.

For container and Vercel deployment steps, see [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## Testing

```bash
.venv/bin/pytest -v
node --test frontend/tests/audio.test.ts
npm --prefix frontend run typecheck
npm --prefix frontend run build
```

Verified results:

- Backend tests (`.venv/bin/pytest -v`): **59 passed** (mocked providers).
- Frontend audio tests (`node --test frontend/tests/audio.test.ts`): **4 passed**.
- Frontend `typecheck` (`tsc --noEmit`): **passed** (0 errors).
- Frontend production build (`next build`): **passed**.
- Production-config local check (`APP_ENV=production DEBUG=false` via `TestClient`): `GET /health` (`200`), `WS /ws/voice` handshake, and disconnect session cleanup (`404`) passed.
- Live integration checks: **Sarvam STT**, **Google Gemini (`gemini-3.5-flash-lite`)**, and **Sarvam TTS** passed live; frontend displays transcripts and plays assistant audio.

## Limitations

- STT and TTS are REST-only (30s audio cap on Sarvam STT, 2,500 chars on Sarvam TTS, 10 MB buffer cap in `/ws/voice`, 29s auto-stop in the browser). Continuous real-time audio streaming is not built yet.
- Sessions live in memory and are deleted on WebSocket disconnect, so deployment must run with `--workers 1` and there is no reconnect/resume yet.
- `InMemorySessionManager.cleanup_expired()` exists but is not yet scheduled on a background timer.
- Browser playback supports `wav`, `mp3`, `aac`, `flac`, and `opus`. Raw telephony codecs (`linear16`, `mulaw`, `alaw`) are rejected with an error message.
- Only Gemini is implemented (`LLM_PROVIDER=openai` raises `ConfigurationError`).
- Cloud deployment has not been performed yet, and `docker build` has not been run locally (Docker CLI unavailable).
- `eslint` is not installed in `frontend/`, and STT/LLM/TTS latency metrics are not implemented yet.

## Planned Next Steps

- Replace REST STT/TTS calls with Sarvam WebSocket streaming for lower turn latency.
- Implement the OpenAI adapter behind `LLMProvider`.
- Add background expired-session cleanup, optional Redis storage for multi-worker deploys, and latency metrics.
- Deploy the backend container and Vercel frontend once a hosting target is configured.

## Docs

- [docs/PROJECT_SPEC.md](docs/PROJECT_SPEC.md) — scope and requirements
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — backend and frontend design
- [docs/ROADMAP.md](docs/ROADMAP.md) — 14-task plan
- [docs/DECISIONS.md](docs/DECISIONS.md) — design decisions (D-01 to D-16)
- [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) — hosting and production setup
- [docs/STATUS.md](docs/STATUS.md) — progress, test results, limitations
