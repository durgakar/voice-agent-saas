# Voice Agent SaaS

Multi-tenant AI voice agent platform for **dealerships**. Phone calls are handled by **NVIDIA PersonaPlex** (full-duplex speech-to-speech) via **Twilio Media Streams**, with **RAG** knowledge injected into the agent persona at call start.

**Repository:** https://github.com/durgakar/voice-agent-saas

---

## Architecture

```
Caller (PSTN)
      │
      ▼
┌─────────────┐     HTTP webhook        ┌──────────────────────────────┐
│   Twilio    │ ──► /twilio/voice/incoming │  FastAPI backend (:8000)     │
│   Voice     │     TwiML <Connect><Stream>│  • Security middleware       │
└─────────────┘                          │  • RAG store                 │
      │                                  │  • Audio bridge              │
      │ WebSocket Media Streams          └──────────────┬───────────────┘
      │ (μ-law 8 kHz JSON frames)                       │
      └──────────────────► /twilio/media ◄────────────────┘
                                    │
                                    │ WebSocket /api/chat (Opus binary)
                                    ▼
                          ┌─────────────────────┐
                          │ NVIDIA PersonaPlex  │
                          │ moshi.server :8998  │
                          │ (GPU — separate)    │
                          └─────────────────────┘
```

Unlike STT → LLM → TTS pipelines, PersonaPlex is **audio-in / audio-out** with low-latency, full-duplex conversation.

---

## Tech stack

| Layer | Technology |
|-------|------------|
| API | Python 3.10+, **FastAPI**, **Uvicorn** |
| Config | **pydantic-settings** (`.env`) |
| Telephony | **Twilio** Voice + Media Streams |
| Voice AI | **NVIDIA PersonaPlex** ([moshi.server](https://github.com/NVIDIA/personaplex)) |
| Audio | **NumPy**, **audioop** (μ-law), **sphn** (Opus) |
| WebSocket client | **websockets** |
| RAG | In-memory lexical retrieval (pluggable) |
| Security | CORS, TrustedHost, security headers, **SlowAPI** rate limits |
| Dashboard | Static HTML/CSS/JS + nginx (Docker) |
| Containers | **Docker Compose** |

---

## How it works

### 1. Call setup

1. Customer dials your Twilio number.
2. Twilio `POST`s to **`/twilio/voice/incoming`**.
3. The API validates the Twilio signature and returns TwiML:

   ```xml
   <Connect><Stream url="wss://YOUR_PUBLIC_HOST/twilio/media"/></Connect>
   ```

4. Twilio opens a WebSocket to **`/twilio/media`** and streams caller audio.

### 2. Audio bridge

The backend (`personaplex_bridge.py`):

1. Opens a WebSocket to PersonaPlex:  
   `{PERSONAPLEX_WS_SCHEME}://{HOST}:{PORT}/api/chat?voice_prompt=…&text_prompt=…&seed=…`
2. Waits for Moshi handshake byte `\x00`.
3. Converts Twilio **μ-law 8 kHz** ↔ PersonaPlex **Opus @ 24 kHz** (via `audio_bridge.py`).
4. Runs two async tasks: Twilio → PersonaPlex and PersonaPlex → Twilio.

### 3. RAG (knowledge base)

- Text is ingested via **`POST /internal/rag/ingest`** or the dashboard.
- Chunks are stored in memory and scored by lexical overlap.
- At session start, retrieved chunks are appended to **`text_prompt`** sent to PersonaPlex (persona + dealership facts).
- RAG does **not** run on every utterance; it shapes the persona for the whole call.

### 4. Dashboard (operators)

- Serves status from **`GET /api/status`** (API health, readiness, RAG chunk count, config summary).
- Allows ingesting dealership knowledge without using curl.

---

## Project structure

```
voice-agent-saas/
├── backend/
│   ├── app/
│   │   ├── main.py                 # FastAPI app
│   │   ├── config.py               # Settings from env
│   │   ├── middleware/security.py  # CORS, headers, rate limits
│   │   ├── routers/
│   │   │   ├── twilio.py           # Voice webhooks + /twilio/media WS
│   │   │   ├── health.py           # /health, /health/ready
│   │   │   ├── dashboard_api.py    # GET /api/status
│   │   │   └── internal.py         # POST /internal/rag/ingest
│   │   ├── services/
│   │   │   ├── personaplex_bridge.py
│   │   │   ├── personaplex_health.py
│   │   │   ├── audio_bridge.py
│   │   │   └── rag.py
│   │   └── twilio_auth.py
│   ├── requirements.txt
│   └── Dockerfile
├── dashboard/                      # Operator UI
├── docker-compose.yml
├── .env.example
└── infra/main.tf
```

---

## Prerequisites

- **Python 3.10+** (local dev)
- **Twilio account** (for phone calls)
- **NVIDIA GPU machine** running PersonaPlex `moshi.server` (for live voice)
- **Public HTTPS URL** (e.g. ngrok) for Twilio webhooks and `wss://` Media Streams

---

## Quick start (local API + dashboard)

No GPU or Twilio required for this step — API and dashboard only.

```bash
git clone https://github.com/durgakar/voice-agent-saas.git
cd voice-agent-saas

cp .env.example .env
# Optional for local dev:
# PERSONAPLEX_READINESS_MODE=off
# TWILIO_SKIP_SIGNATURE_VALIDATION=true

# Backend
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

In a second terminal:

```bash
cd dashboard
python3 -m http.server 3100 --bind 127.0.0.1
```

| URL | Purpose |
|-----|---------|
| http://127.0.0.1:3100 | **Dashboard** |
| http://127.0.0.1:8000/docs | Swagger API docs |
| http://127.0.0.1:8000/health | Liveness |
| http://127.0.0.1:8000/health/ready | Readiness (PersonaPlex probe) |

Load sample knowledge:

```bash
curl -X POST http://127.0.0.1:8000/internal/rag/ingest \
  -H "Content-Type: application/json" \
  -d '{"text":"Open Mon-Sat 9-6. Oil changes from $49.","doc_id":"dealership"}'
```

---

## Docker Compose

```bash
cp .env.example .env
docker compose up --build
```

| Service | Port |
|---------|------|
| backend | 8000 |
| dashboard | 3000 |

Optional TCP stub for readiness testing (no GPU):

```bash
docker compose --profile personaplex-stub up
# Set PERSONAPLEX_HOST=personaplex-tcp-stub and PERSONAPLEX_READINESS_MODE=tcp in .env
```

---

## PersonaPlex (GPU server)

PersonaPlex runs **outside** this repo. See [NVIDIA/personaplex](https://github.com/NVIDIA/personaplex):

1. Accept the Hugging Face model license for `nvidia/personaplex-7b-v1`.
2. Set `HF_TOKEN`.
3. Install moshi and start the server:

   ```bash
   SSL_DIR=$(mktemp -d)
   HF_TOKEN=your_token python -m moshi.server --ssl "$SSL_DIR" --host 0.0.0.0
   ```

4. Point this app at it via `.env`:

   ```env
   PERSONAPLEX_HOST=127.0.0.1
   PERSONAPLEX_PORT=8998
   PERSONAPLEX_WS_SCHEME=ws
   ```

For self-signed TLS, use `PERSONAPLEX_WS_SCHEME=wss` and `PERSONAPLEX_VERIFY_SSL=false` in dev only.

---

## Live phone demo (Twilio + ngrok)

1. Run PersonaPlex on GPU (`:8998`).
2. Run this backend (`:8000`).
3. Expose the API: `ngrok http 8000`
4. Set in `.env`:

   ```env
   PUBLIC_BASE_URL=https://YOUR-NGROK-SUBDOMAIN.ngrok.io
   TWILIO_SKIP_SIGNATURE_VALIDATION=true   # dev/ngrok only
   PERSONAPLEX_READINESS_MODE=ws           # optional deep check
   ```

5. Twilio Console → your number → Voice webhook:  
   `https://YOUR-NGROK-SUBDOMAIN.ngrok.io/twilio/voice/incoming`
6. Ingest RAG knowledge, then call the number.

---

## Environment variables

See [`.env.example`](.env.example). Key settings:

| Variable | Description |
|----------|-------------|
| `PUBLIC_BASE_URL` | Public HTTPS origin (no trailing slash) for TwiML `<Stream>` |
| `TWILIO_AUTH_TOKEN` | Twilio webhook signature validation |
| `TWILIO_SKIP_SIGNATURE_VALIDATION` | Dev only — skip signature check |
| `TWILIO_MEDIA_STREAM_TOKEN` | Optional `?token=` on Stream URL |
| `PERSONAPLEX_HOST` / `PORT` / `WS_SCHEME` | PersonaPlex moshi.server location |
| `PERSONAPLEX_VOICE_PROMPT` | e.g. `NATF2.pt` |
| `PERSONAPLEX_TEXT_PROMPT_BASE` | Dealership agent persona text |
| `PERSONAPLEX_RAG_SEED_QUERY` | Query used to pull RAG context into prompt |
| `PERSONAPLEX_READINESS_MODE` | `off` \| `tcp` \| `ws` |
| `ADMIN_API_KEY` | Protects `/internal/*` when set (required in production) |
| `ENVIRONMENT` | `development` or `production` |

---

## API endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/` | Service info |
| GET | `/health` | Liveness |
| GET | `/health/ready` | Readiness (503 if PersonaPlex unreachable) |
| GET | `/api/status` | Dashboard aggregate status |
| GET/POST | `/twilio/voice/incoming` | TwiML → Media Stream |
| WS | `/twilio/media` | Twilio Media Streams bridge |
| POST | `/internal/rag/ingest` | Load knowledge base text |
| POST | `/twilio/sms/incoming` | SMS stub |
| POST | `/twilio/status` | Call status callback stub |

Full interactive docs: **`/docs`**

---

## Security

- Twilio **`RequestValidator`** on HTTP webhooks.
- Optional Media Stream **`?token=`** on WebSocket.
- **SlowAPI** rate limits on Twilio and internal routes.
- **CORS**, security headers, optional **TrustedHost** in production.
- **`ADMIN_API_KEY`** required for internal routes when `ENVIRONMENT=production`.

Never commit `.env` — it is gitignored.

---

## Roadmap / extensions

- Vector DB RAG (pgvector, Pinecone, etc.)
- Multi-tenant isolation (per-dealer RAG + prompts)
- Persist call logs from `/twilio/status`
- Real dashboard SPA with auth
- Production deploy (Render, Fly, AWS) + GPU node pool for PersonaPlex

---

## License

See repository license. PersonaPlex model weights are under the [NVIDIA Open Model License](https://github.com/NVIDIA/personaplex).
