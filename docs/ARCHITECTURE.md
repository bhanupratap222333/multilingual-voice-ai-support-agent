# Architecture

## Overview

```text
Browser Frontend (Next.js, frontend/)
        │  WebSocket (JSON events, base64 audio)
        ▼
FastAPI Backend (app/api/ws/voice.py)
        │
        ▼
VoicePipeline (app/orchestrator/voice_pipeline.py)
   ├── SarvamSTTService       (app/services/stt/)      — REST /speech-to-text
   ├── LLMProvider / Gemini   (app/services/llm/)      — google-genai 3.x stream
   ├── SarvamTTSService       (app/services/tts/)      — REST /text-to-speech
   └── InMemorySessionManager (app/services/session/)  — TTL + bounded history
```

## Backend

### Stack
- Python 3.12 (with `from __future__ import annotations`)
- FastAPI + Uvicorn (`uvicorn[standard]`), native WebSockets
- Pydantic v2 + `pydantic-settings` (`SecretStr`)
- `httpx` for Sarvam REST calls and `TestClient`; `google-genai` 3.x (`3.12.0`, uses `httpx2` internally)
- In-memory session dict with `asyncio.Lock` and sliding TTL
- `pytest` (59 mocked tests)

### Layout

```text
.
├── AGENTS.md                        # Permanent development rules
├── Dockerfile                       # Single-worker non-root backend image
├── .dockerignore
├── .env.example
├── .gitignore
├── requirements.txt
├── README.md
├── docs/
│   ├── PROJECT_SPEC.md
│   ├── ARCHITECTURE.md
│   ├── ROADMAP.md
│   ├── DECISIONS.md
│   ├── DEPLOYMENT.md
│   ├── STATUS.md
│   └── screenshots/                 # main-ui.png, language-selector.png, voice-demo.mov
├── app/
│   ├── main.py                      # App factory, lifespan hooks, HTTP AppError handler
│   ├── core/
│   │   ├── config.py                # Pydantic Settings from .env
│   │   ├── exceptions.py            # AppError subclasses, public_message, redaction helpers
│   │   └── logging.py               # Stdout formatter + session/turn/op/code context
│   ├── api/
│   │   ├── routes/health.py         # GET /health (liveness + boolean provider flags)
│   │   └── ws/voice.py              # WS /ws/voice, chunk buffering, barge-in task cancel
│   ├── schemas/
│   │   ├── messages.py              # Discriminated inbound/outbound WS event schemas
│   │   └── session.py               # SessionMessage and SessionData models
│   ├── services/
│   │   ├── stt/                     # STTProvider interface + Sarvam REST client (saaras:v4)
│   │   ├── tts/                     # TTSProvider interface + Sarvam REST client (bulbul:v3)
│   │   ├── llm/                     # LLMProvider, factory, Gemini adapter, prompts
│   │   └── session/                 # InMemorySessionManager
│   ├── orchestrator/
│   │   └── voice_pipeline.py        # Cancellable turn runner (STT → LLM stream → TTS)
│   └── utils/                       # Empty placeholder package
├── tests/
│   ├── test_error_handling.py       # Error sanitization, redaction, logging context
│   ├── test_health.py               # Health endpoint, config, HTTP AppError handler
│   ├── test_llm.py                  # Mocked Gemini adapter, streaming, factory, prompts
│   ├── test_session.py              # Session CRUD, history cap, TTL expiry
│   ├── test_stt.py                  # Mocked Sarvam STT REST client
│   ├── test_tts.py                  # Mocked Sarvam TTS REST client
│   └── test_voice_pipeline.py       # WS schemas, turn flow, barge-in cancellation
└── frontend/                        # Next.js 15 App Router client (details below)
```

### Key Choices & Current Notes
- **REST vs. streaming for Sarvam:** `SarvamSTTService` hits REST `/speech-to-text` (max 30s audio/request) and `SarvamTTSService` hits REST `/text-to-speech` (max 2,500 chars/request, returns complete base64 audio). `/ws/voice` buffers incoming `audio.input` chunks (10 MB cap) until `is_final=true`. Real-time Sarvam WebSocket streaming is not built yet.
- **Modular LLM layer:** `VoicePipeline` depends only on `LLMProvider`. `create_llm_provider()` selects the adapter from `LLM_PROVIDER`. Only Gemini is implemented (currently configured with `gemini-3.5-flash-lite`); `openai` raises `ConfigurationError`.
- **Transport boundary:** `app/api/` handles HTTP/WebSocket framing, buffering, and task lifecycle—no direct provider SDK or HTTP calls.
- **Barge-in cancellation:** `app/api/ws/voice.py` runs each turn inside a cancellable `asyncio.Task` guarded by an incrementing `turn_id` and `send_lock`. `VoicePipeline.process_turn()` never swallows `asyncio.CancelledError`. An explicit `interrupt` or a new final `audio.input` cancels the active task and drops any queued stale sends.
- **Error separation & logging:** `AppError` stores an internal `message` (with secrets redacted) separately from `public_message` (sent to clients). `SessionContextFilter` attaches `session`, `turn`, `op`, and `code` to log records via `contextvars`.
- **Session lifecycle:** Sessions live in memory and are deleted when the WebSocket closes, so production must run `--workers 1` until shared storage is added. `cleanup_expired()` exists but is not yet run on a background timer.

## Frontend (`frontend/`)

Implemented in Tasks 11–12 with **Next.js 15 (App Router)**, **React 19**, **TypeScript**, and **Tailwind CSS v4** (`D-15`). No extra UI or icon libraries.

```text
frontend/
├── .env.example                     # NEXT_PUBLIC_WS_URL
├── package.json
├── next.config.ts
├── tsconfig.json
├── postcss.config.mjs
├── src/
│   ├── app/                         # layout.tsx, page.tsx, globals.css
│   ├── components/
│   │   ├── VoiceConsole.tsx         # Main layout tying controls, status, transcript
│   │   ├── TranscriptView.tsx       # User/assistant bubbles, streaming cursor, interrupt tag
│   │   ├── CallControls.tsx         # Start/End session, Speak/Stop & Send, Mute, Interrupt
│   │   ├── ConnectionStatus.tsx     # Connection pill and turn state badge
│   │   └── LanguageSelector.tsx     # 12 Indian language options
│   ├── hooks/
│   │   └── useVoiceConnection.ts    # WS lifecycle, MediaRecorder capture, audio playback
│   ├── lib/
│   │   ├── audio.ts                 # MIME selection, 256 KB chunking, base64 encode/decode
│   │   └── languages.ts             # Mirrors app/services/llm/prompts.py locales
│   └── types/voice.ts               # Mirrors app/schemas/messages.py events
└── tests/audio.test.ts              # Unit tests via Node built-in test runner
```

- **Recording:** Uses `MediaRecorder` with MIME negotiation (`webm`, `ogg`, `mp4`), auto-stops at 29s to stay under Sarvam's 30s REST limit, and sends 256 KB raw binary chunks base64-encoded individually (`is_final: false` then `true`).
- **Playback:** Decodes base64 `audio.output` for browser-playable codecs (`wav`, `mp3`, `aac`, `flac`, `opus`), revokes object URLs, and stops immediately on interrupt, starting a new recording, disconnect, or unmount. Raw telephony codecs (`linear16`, `mulaw`, `alaw`) show an error message instead of failing silently.
- **Cleanup:** Releases mic tracks, timers, recorders, object URLs, and WebSockets on disconnect/unmount, including if a session closes while the mic permission prompt is still open.
