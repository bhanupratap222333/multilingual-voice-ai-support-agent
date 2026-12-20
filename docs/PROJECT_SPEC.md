# Project Specification

## Objective
Build a multilingual voice customer support web app for Hindi and other Indian languages, using FastAPI, WebSockets, Sarvam AI (STT and TTS), and a swappable LLM interface starting with Google Gemini.

## Target Languages
Default language is configurable via `DEFAULT_LANGUAGE` (`hi-IN`). Supported BCP-47 locales in the prompt and UI config are:

`hi-IN`, `en-IN`, `bn-IN`, `ta-IN`, `te-IN`, `mr-IN`, `gu-IN`, `kn-IN`, `ml-IN`, `pa-IN`, `od-IN`, `as-IN`

Sarvam STT also accepts `"unknown"` to auto-detect the spoken language.

## Functional Requirements

1. **Multilingual support replies:** Respond briefly and naturally in the selected or detected language using dedicated customer support system prompts (`app/services/llm/prompts.py`). Keep replies short for speech output and avoid fabricating account or order details.
2. **Speech-to-text (Sarvam AI):** Convert user speech audio into text using Sarvam AI STT (`saaras:v4`), supporting Hindi, Indian English, other Indic locales, and auto-detection.
3. **LLM generation:** Generate responses behind an async, streaming-ready `LLMProvider` interface. Gemini is the first adapter; OpenAI is planned later without changing the orchestrator.
4. **Text-to-speech (Sarvam AI):** Synthesize assistant replies into audio using Sarvam AI TTS (`bulbul:v3`) in the matching language.
5. **WebSocket transport:** Exchange audio payloads, transcripts, streamed assistant text, synthesized audio, turn states, and control events over `WS /ws/voice`.
6. **Conversation memory & sessions:** Track `session_id`, language preference, chronological `user`/`assistant` messages, and timestamps per session. Bound history with `MAX_HISTORY_TURNS` and expire idle sessions with `SESSION_TTL_SECONDS`. Start with in-memory storage (no Redis or database).
7. **Barge-in / interruption:** Let the user interrupt while the assistant is thinking or speaking. Cancel the in-flight `asyncio` turn task cleanly, suppress stale text/audio, stop client playback, and return to `listening`.
8. **Error handling & logging:** Map failures through typed exceptions (`STTError`, `LLMError`, `TTSError`, `SessionError`, `ConfigurationError`) to safe client-facing error payloads without leaking keys, provider internals, or tracebacks. Log `session_id`, `turn_id`, `operation`, and `error_code`.

> **Current transport scope:** Sarvam STT and TTS currently run over REST APIs (buffered audio input until `is_final=true`, complete audio output). Continuous audio streaming and per-stage latency metrics are future enhancements.

## Non-Functional Requirements

- **Security:** Load credentials from environment variables via `SecretStr`. Never hardcode secrets. Allow local startup when keys are missing.
- **Maintainability:** Keep transport (`app/api/`), schemas (`app/schemas/`), provider clients (`app/services/`), and orchestration (`app/orchestrator/`) separated.
- **Testability:** Unit and WebSocket tests must run without paid API calls by mocking external providers.
- **Simplicity:** Avoid premature infrastructure (no Redis, database, or Kubernetes) while building and validating core features.
