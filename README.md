# pack-intel-x

Multi-tenant AI-powered competitive analysis backend with FastAPI, PostgreSQL, n8n, and Gmail OAuth.

## Architecture

- **Backend**: FastAPI (Python 3.12+, async)
- **Database**: PostgreSQL with SQLAlchemy 2.0 + Alembic
- **Workflow**: Self-hosted n8n (Docker) — research → Gemini → callback → email
- **LLM**: Google Gemini (JSON mode)
- **Search**: Tavily API (search + extract)
- **Email**: Gmail API with OAuth 2.0

See [IMPLEMENTATION.md](IMPLEMENTATION.md) for design decisions and tradeoffs.

## Prerequisites

- Docker and Docker Compose
- uv (Python package manager)
- Google Cloud project with OAuth credentials (Gmail API enabled)
- Tavily API key
- Google Gemini API key

## Quick Start

1. Copy environment template:
   ```bash
   cp .env.example .env
   ```

2. Edit `.env` with your API keys and secrets:
   - Generate JWT secret: `openssl rand -hex 32`
   - Generate Fernet key: `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`
   - Add your Google OAuth credentials, Gemini API key, Tavily API key, and n8n/internal secrets

3. Start services:
   ```bash
   docker compose up -d
   ```

4. Run database migrations:
   ```bash
   docker compose exec backend uv run alembic upgrade head
   ```

5. Configure n8n environment variables (Tavily/Gemini/n8n/internal keys) and restart n8n:
   ```bash
   docker compose up -d --force-recreate n8n
   ```

6. Access services:
   - Backend API: http://localhost:8000
   - API Docs: http://localhost:8000/docs
   - n8n UI: http://localhost:5678

## n8n Workflow Import

1. Open n8n at http://localhost:5678
2. Import workflow from `n8n/workflows/competitive_analysis_workflow.json`
3. Ensure the n8n container has these env vars (set in `docker-compose.yml` or n8n `.env`):
   - `TAVILY_API_KEY`
   - `GEMINI_API_KEY`
   - `N8N_CALLBACK_SECRET` (must match backend `N8N_CALLBACK_SECRET`)
   - `INTERNAL_API_KEY` (must match backend `INTERNAL_API_KEY`)
4. Activate the workflow
5. Test with a sample company — the analysis should move `queued → running → completed` and, if configured, send an email

## API Endpoints (summary)

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/auth/register` | Register customer |
| POST | `/api/v1/auth/login` | Login |
| GET | `/api/v1/auth/me` | Current customer |
| POST | `/api/v1/analyses` | Create analysis (queued) |
| GET | `/api/v1/analyses` | List own analyses |
| GET | `/api/v1/analyses/{id}` | Get analysis (with report when completed) |
| POST | `/api/v1/analyses/{id}/send` | Queue email delivery |
| POST | `/api/v1/webhooks/n8n/callback` | n8n result callback (HMAC) |
| POST | `/api/v1/internal/email/send` | Internal email send (n8n → backend) |
| GET/POST/DELETE | `/api/v1/integrations/google/*` | Gmail OAuth connect/callback/status/disconnect |

## Google OAuth Setup

1. Create a Google Cloud project
2. Enable Gmail API
3. Configure OAuth consent screen (add test users)
4. Create OAuth 2.0 credentials
5. Add redirect URI: `http://localhost:8000/api/v1/integrations/google/callback`
6. Add credentials to `.env`

## Testing

```bash
cd backend
uv run pytest tests/ -v
```

Current: **38 integration tests passing** (auth, tenant isolation, analyses, webhook HMAC, email delivery success/failure, failure scenarios, concurrency).

## Project Structure

```
pack-intel-x/
├── backend/
│   ├── app/
│   │   ├── api/routes/
│   │   ├── core/
│   │   ├── models/
│   │   ├── schemas/
│   │   ├── services/
│   │   └── integrations/
│   ├── alembic/
│   ├── tests/
│   └── pyproject.toml
├── n8n/
│   └── workflows/
│       └── competitive_analysis_workflow.json
├── docker-compose.yml
├── .env.example
├── IMPLEMENTATION.md
└── README.md
```
