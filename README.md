# 🎬 ReelMind AI
ReelMind AI is an **AI-powered Instagram Reel Summarization** application that extracts information from Instagram Reels, converts their audio into text, and generates structured summaries using Google's Gemini models.

An end-to-end AI pipeline and Telegram bot that extracts audio from Instagram Reels, transcribes speech locally using OpenAI Whisper, generates structured summaries using Google Gemini, and caches results in PostgreSQL behind a FastAPI backend.

---

## Features
- **Telegram Bot**: Paste a reel link and get a formatted summary. Commands: `/start`, `/help`.
- **Automated Media & Audio Pipeline:** Downloads Reel metadata and audio via `yt-dlp` and `ffmpeg` with automatic temporary-file cleanup.
- **Local Speech-to-Text:** Runs OpenAI Whisper (`small` model) in-process on CPU without paid transcription APIs.
- **Structured AI Summarization:** Uses Google Gemini (`gemini-3.5-flash`) with Pydantic-validated schemas to produce `title`, `summary`, `detailed_summary`, `key_takeaways`, `tools_mentioned`, `category`, `keywords`, `action_items`.
- **REST API**: Analyze a reel or fetch a stored analysis over HTTP, with documented error codes.
- **PostgreSQL Caching:** Stores analyzed Reels keyed by Instagram shortcode in an asynchronous PostgreSQL database (`SQLAlchemy` + `asyncpg`) to serve repeat queries instantaneously.
- **Production-Ready Containerization:** Packaged with Docker (`python:3.12-slim`), CPU-only PyTorch, pre-baked Whisper model weights, single-process webhook architecture, and Railway deployment support.

---

## Architecture

```text
                         User
                           ↓
                  Instagram Reel URL
                           ↓
              +------------+------------+
              |                         |
         Telegram Bot                REST API
              |                         |
              +------------+------------+
                           ↓
                    URL Validation
                           ↓
                    Extract Shortcode
                           ↓
                 Check PostgreSQL Cache
                           ↓
                  +--------+--------+
                  ↓                 ↓
              Cache Hit         Cache Miss
                  ↓                 ↓
             Return Saved      Reel Extraction
                Result              ↓
                              Extract Metadata
                                and Audio
                                    ↓
                              Audio Processing
                                 (FFmpeg)
                                    ↓
                                 Whisper
                               Transcription
                                    ↓
                            Build AI Context
                                    ↓
                              Gemini Analysis
                                    ↓
                             Structured Output
                                    ↓
                            Save to PostgreSQL
                                    ↓
                              Return Result
```

---

## Design

- **One shared pipeline:** The bot and the API both call the same `ReelPipeline` (created once via `get_pipeline()`), so Whisper and the Gemini client are loaded a single time and behave identically in both.
- **A single cache table:** `reel_records` is keyed by reel shortcode and exists only for caching. There is no per-user history or tracking, by design.
- **Concurrency-safe inserts:** Saves use a savepoint plus `IntegrityError` handling, so two simultaneous requests for the same new reel don't fail or lose work.
- **Failures don't lose results** A cache-read failure counts as a miss, and a save failure still returns the analysis to the user.
- **Fast webhook responses:** The `/webhook` route puts the update on the bot's queue and returns immediately. Waiting for the whole ~60 s pipeline would make Telegram retry and duplicate the work. A wrong secret returns a real `403`, and the app refuses to start in webhook mode without a secret.
- **Secrets stay out:** `.env`, cookies and downloaded media are git-ignored and docker-ignored. The image contains no credentials.
- **User-safe errors:** Every pipeline error maps to a friendly message plus a `kind`. Details go to the logs only.
- **Retries where they help:** Transient Gemini and network errors are retried with exponential backoff, while permanent errors (bad key, invalid request) are not.
- **Database setup:** Tables are created with `create_all` at startup. For a single-table cache this is simple and sufficient, and a migration tool such as Alembic can be added if the schema grows.

---

## Tech Stack

| Layer | Technology |
|------|------------|
| **Language** | Python 3.12 |
| **Web Framework** | FastAPI + Uvicorn |
| **Telegram Interface** | `python-telegram-bot` |
| **Speech-to-Text** | OpenAI Whisper (`small`) |
| **LLM** | Google Gemini (`gemini-3.5-flash`) |
| **Reel Extraction & Audio Download** | `yt-dlp`, `ffmpeg` |
| **Database & ORM** | PostgreSQL, SQLAlchemy (Async), `asyncpg` |
| **Configuration & Validation** | Pydantic v2, `pydantic-settings` |
| **Containerization & Hosting** | Docker, Railway |

---

## Project Structure

```text
Reel Mind/
├── api/
│   ├── routes.py
│   └── schemas.py
├── bot/
│   ├── formatter.py
│   ├── handlers.py
│   ├── polling.py
│   └── webhook.py
├── database/
│   ├── connection.py
│   ├── crud.py
│   └── models.py
├── extractor/
│   └── reel_extractor.py
├── pipeline/
│   └── orchestrator.py
├── summarizer/
│   ├── analysis_schema.py
│   ├── context_builder.py
│   ├── gemini_service.py
│   └── prompts.py
├── transcriber/
│   └── whisper_service.py
├── utils/
│   ├── config.py
│   ├── logger.py
│   └── validators.py
├── .dockerignore
├── .env.example
├── .gitignore
├── Dockerfile
├── main.py
├── railway.toml
└── requirements.txt
```

---

## API Reference

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/` | Service metadata and status |
| `GET` | `/health` | Health check verifying database connectivity |
| `POST` | `/api/reels/analyze` | Extract, Transcribe and Summarize a reel from a URL |
| `GET` | `/api/reels/{shortcode}` | Fetch a previously analyzed Reel from PostgreSQL |
| `POST` | `/webhook` | Internal Telegram webhook receiver |

### Example: Analyze a Reel

```bash
curl -X POST http://localhost:8080/api/reels/analyze \
  -H "Content-Type: application/json" \
  -d '{"url": "https://www.instagram.com/reel/ABC123xyz/"}'
```

Response:

```json
{
  "url": "https://www.instagram.com/reel/<shortcode>/",
  "shortcode": "<shortcode>",
  "uploader": "someone",
  "cached": false,
  "title": "…",
  "summary": "…",
  "detailed_summary": "…",
  "key_takeaways": ["…"],
  "tools_mentioned": ["…"],
  "category": "…",
  "keywords": ["…"],
  "action_items": ["…"]
}
```

---

## Local Setup & Development
### Prerequisites
- Python 3.12+
- PostgreSQL 15+ running locally
- `ffmpeg` installed (`brew install ffmpeg` on macOS, `sudo apt install ffmpeg` on Ubuntu/Debian)

### Installation

1. **Clone the repository:**
   ```bash
   git clone https://github.com/madhav2905/Reel-Bot.git
   cd Reel-Bot
   ```

2. **Create and activate a virtual environment:**
   ```bash
   python3 -m venv venv
   source venv/bin/activate
   ```

3. **Install dependencies:**
   ```bash
   pip install --upgrade pip
   pip install -r requirements.txt
   ```

4. **Configure environment variables:**
   ```bash
   cp .env.example .env
   # Edit .env with your TELEGRAM_BOT_TOKEN, GEMINI_API_KEY, and local DATABASE_URL
   ```

### Running Locally

1. **Start the FastAPI server** (keep `WEBHOOK_URL` empty in `.env` for local development):
   ```bash
   python main.py
   ```
   - Interactive Swagger UI: `http://localhost:8080/docs`
   - Health check: `http://localhost:8080/health`

2. **Start the Telegram bot in polling mode** (in a second terminal):
   ```bash
   python -m bot.polling
   ```

---

## Cloud Deployment (Railway)

1. Create a new Railway project from this GitHub repository (Railway builds automatically using `Dockerfile` and `railway.toml`).
2. Add a managed **PostgreSQL** database service in the same project.
3. Generate a public domain on port `8080` under **Settings → Networking**.
4. Configure the following service variables:
   - `APP_ENV=production`
   - `TELEGRAM_BOT_TOKEN=<your_token>`
   - `GEMINI_API_KEY=<your_key>`
   - `GEMINI_MODEL=gemini-3.5-flash`
   - `WEBHOOK_URL=https://<your-domain>.up.railway.app`
   - `WEBHOOK_SECRET=<random_url_safe_secret>`
   - `DATABASE_URL=${{Postgres.DATABASE_URL}}`

> **Note:** Telegram allows only one active update mechanism per bot token. Stop any local `bot.polling` process once `WEBHOOK_URL` is active in production.

---

## Known Limitations

- **Cloud Datacenter IP Restrictions:** Instagram aggressively rate-limits and redirects unauthenticated requests originating from cloud provider IP ranges (such as AWS/Railway) to a login wall (`HTTP 429` / login redirect). Consequently, live Reel extraction works reliably from residential networks locally, whereas cloud-hosted instances require authenticated session cookies (`cookiefile`) or residential proxy egress to bypass Instagram's anonymous datacenter block.
- **Memory:** Whisper `small` needs roughly 2 GB of RAM, so very small hosting plans may run out of memory during transcription.
- **Latency:** A new reel takes about 30 to 60 seconds, mostly Gemini (including its internal reasoning time) and Whisper. Cached reels are instant.
- **Public Reels Only:** Private or deleted reels can't be fetched.
- **Single process:** One worker keeps the Whisper model in memory once. There is no job queue yet.

---

## License
MIT License
