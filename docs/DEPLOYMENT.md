# Deployment Guide

This guide covers minimal production deployment for the **Multilingual Voice AI Customer Support Agent** using a single-container backend host and a static/managed Next.js frontend host. No Kubernetes, Redis, or database is introduced.

## Hosting Target (Approved Simple Split)

| Component | Recommended Target | Entry / Root |
|-----------|--------------------|--------------|
| FastAPI Backend (`GET /health`, `WS /ws/voice`) | Single-container host (e.g., Render, Railway, Cloud Run, Fly.io) | Root `Dockerfile` |
| Next.js Frontend | Vercel | Root Directory: `frontend` |

> **Important (In-Memory Sessions):** Keep the backend at **1 worker / 1 instance** (`--workers 1`) while `InMemorySessionManager` (`D-08`) is in use. Running multiple workers or horizontally scaling without shared session storage will isolate sessions per process.

## Environment Variables

Configure these strictly in your host's secret/environment dashboard. Never commit `.env` or `.env.local`.

### Backend (FastAPI Container)
| Variable | Production Value | Required |
|----------|------------------|----------|
| `APP_ENV` | `production` | Recommended |
| `DEBUG` | `false` | Recommended |
| `LOG_LEVEL` | `INFO` | Recommended |
| `PORT` | Assigned by platform (defaults to `8000`) | Platform-managed |
| `SARVAM_API_KEY` | Your Sarvam AI subscription key | Required for STT/TTS |
| `SARVAM_BASE_URL` | `https://api.sarvam.ai` | Default OK |
| `LLM_PROVIDER` | `gemini` *(only implemented adapter)* | Default OK |
| `GEMINI_API_KEY` | Your Google Gemini API key | Required for LLM |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` *(currently configured; code default is `gemini-2.0-flash`)* | Recommended |
| `DEFAULT_LANGUAGE` | `hi-IN` | Default OK |
| `SESSION_TTL_SECONDS` | `1800` | Default OK |
| `MAX_HISTORY_TURNS` | `20` | Default OK |

*Note: `OPENAI_API_KEY` / `OPENAI_MODEL` are reserved and unused until Task 9 is implemented.*

### Frontend (Vercel / Next.js)
| Variable | Production Value | Required |
|----------|------------------|----------|
| `NEXT_PUBLIC_WS_URL` | `wss://<your-backend-host>/ws/voice` | Yes |

> **HTTPS / WSS Requirement:** Browsers restrict `navigator.mediaDevices.getUserMedia` (microphone capture) to secure contexts (`https://` or `localhost`). Always deploy the frontend over `https://` and connect to the backend over `wss://`.

## Build & Start Commands

### Backend (Container)
```bash
docker build -t voice-support-backend .
docker run --rm -p 8000:8000 --env-file .env voice-support-backend
```

### Frontend (Vercel / Local Production Verification)
```bash
npm --prefix frontend install
npm --prefix frontend run typecheck
npm --prefix frontend run build
npm --prefix frontend run start
```

## Verification Steps

1. **HTTP health check:**
   ```bash
   curl https://<your-backend-host>/health
   ```
   Confirm HTTP `200`, `"status": "ok"`, and `"providers": { "sarvam_configured": true, "llm_configured": true }` (no secrets are exposed).
2. **WebSocket handshake check:**
   Open `wss://<your-backend-host>/ws/voice`, send:
   ```json
   {"type": "session.start", "language_code": "hi-IN"}
   ```
   Confirm the server replies with `{"type": "session.ready", "session_id": "...", "language_code": "hi-IN"}`.
3. **End-to-end voice check:**
   Run a live browser call on the deployed `https://` frontend to confirm STT → Gemini → TTS playback and interruption handling.

## Current Deployment Status & Limitations

- **Cloud deployment not performed:** Hosting accounts have not been configured or deployed yet.
- **Docker CLI unavailable locally:** `Dockerfile` has not been built locally in this environment.
- **REST STT/TTS:** Sarvam STT (max 30s audio/request) and TTS (max 2,500 chars/request) remain REST-based with buffered `audio.input` turns.
- **Single-instance only:** Sessions live in memory and are deleted on WebSocket disconnect.
