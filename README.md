# CTL Board Meeting — API (ctl-board-api)

Backend for the CTL Engineering board meeting application. The companion frontend lives in **ctl-board-ui** (sibling folder).

## What it does

A private web app used by roughly 10 people to run CTL Engineering's board meetings end-to-end:

- **Chair** schedules meetings, sets the agenda, publishes it to the board.
- **Executives** (CEO, COO, CFO, CIO, CGO) upload their consolidated reports; the AI reads each report and suggests agenda items.
- **Secretary** takes live notes during the meeting; those notes become the draft minutes.
- **All board members** read the agenda, documents, and minutes; leave private personal notes.

## Stack

| Layer | Technology |
|---|---|
| Language | Python 3.12 |
| Framework | FastAPI + Uvicorn |
| ORM / migrations | SQLAlchemy 2 + Alembic |
| Database | PostgreSQL 16 (tsvector full-text search) |
| File storage | MinIO (S3-compatible, self-hosted) |
| Job queue | RQ + Redis |
| AI | Gemma 4 via Ollama (CTL's own GPU server — no cloud AI) |
| Speech | faster-whisper |
| Auth | Email + Argon2id password + mandatory TOTP 2-FA, httpOnly session cookie + CSRF |

## AI models used

All AI runs on-premises on CTL's own GPU server. No data leaves the network.

| Model | Purpose |
|---|---|
| **Gemma 4 26B** (`gemma4-16k`) | Reads the executives' consolidated reports and proposes agenda items |
| **faster-whisper large-v3** | Transcribes audio recordings of meetings |

The only entry point to the AI is `app/ai/llm_client.py`. Prompts are never logged; AI output always requires a human approval step before it appears on the agenda.

## Third-party services / APIs

None at runtime. The application is entirely self-hosted:

- **MinIO** — S3-compatible object store for uploaded documents.
- **Ollama** — local LLM runtime for Gemma; exposes an OpenAI-compatible endpoint on port 11434.
- **Redis** — job queue back-end for RQ.
- **Mailpit** (development only) — catches outgoing email without sending it.
- **PostgreSQL 16** — primary database.

There are no calls to external cloud APIs (no OpenAI, no Google, no AWS, no CDNs) at runtime.

## Run locally

### Prerequisites

- Python 3.12
- PostgreSQL 16 running on port 5432
- Redis running

### With Docker Compose (easiest)

```bash
cp .env.example .env          # fill in SESSION_SECRET at minimum
docker compose up             # API on :8000, Mailpit on :8025
```

### Without Docker (bare-metal / Windows dev)

```bash
# 1. Create virtualenv and install dependencies
python -m venv .venv
.venv\Scripts\activate        # Windows
# source .venv/bin/activate   # macOS / Linux
pip install -e ".[dev]"

# 2. Configure environment
cp .env.example .env
# Edit DATABASE_URL in .env:
# DATABASE_URL=postgresql+psycopg://ctl:ctl@localhost:5432/ctl_board

# 3. Set up the database
make migrate    # alembic upgrade head
make seed       # load 10 personas + sample meetings (optional)

# 4. Start the API
make dev        # uvicorn with hot-reload → http://localhost:8000
```

### All commands

```bash
make dev        # start API with hot-reload on :8000
make migrate    # run database migrations (alembic upgrade head)
make seed       # seed 10 personas + demo meetings
make check      # lint + type-check + all tests (must pass before PR)
make test       # pytest only
```

Equivalent without Make:

```bash
uvicorn app.main:app --reload   # start API
alembic upgrade head            # run migrations
python -m app.seed              # seed data
ruff check . && mypy .          # lint + type-check
pytest                          # tests
```

### Environment variables

Copy `.env.example` to `.env` and fill in the values marked `CHANGE_ME`. Key variables:

| Variable | Description |
|---|---|
| `DATABASE_URL` | SQLAlchemy connection string for Postgres |
| `SESSION_SECRET` | Random 64-hex-char string — generate with `python -c "import secrets; print(secrets.token_hex(32))"` |
| `LLM_BASE_URL` | Ollama endpoint (default `http://localhost:11434/v1`) |
| `LLM_MODEL` | Model name (`gemma4-16k` on production, `gemma3:4b` locally) |
| `CTL_DOCS_PATH` | Path to the CTL board documents folder (never committed to Git) |
| `FEATURE_BOARD_CYCLE` | `true` enables the CR-01 full board cycle; `false` = release-1 only |
| `APP_TODAY` | `real` uses the system clock; a date string freezes the app's "today" (UAT / dev only) |

## Run tests

```bash
make check    # lint + type check + all tests (must pass before every PR)
make test     # pytest only
```

Tests need a live Postgres. Set `DATABASE_URL` in your environment or `.env` before running.

## Deployment

Production runs bare-metal (PM2 + nginx), not Docker. The deploy branch is `Deployment`.

### API deploy

```bash
# 1. commit and push your work branch, then:
git checkout Deployment
git pull
git merge --no-ff <your-branch> -m "Merge <your-branch> into Deployment"
git push origin Deployment
```

Pushing to `Deployment` triggers CI, which runs `alembic upgrade head` and restarts the API process (PM2) automatically in about 30 seconds.

### UI deploy

There is no CI for the frontend. Build locally, then copy manually:

```bash
# On your machine, inside ctl-board-ui:
npm run build
scp -r dist adminuser@165.245.234.199:~/ctl-board-dist
```

```bash
# On the server:
sudo cp -r ~/ctl-board-dist/* /var/www/ctl-board-site/
sudo chown -R www-data:www-data /var/www/ctl-board-site
sudo chmod -R 755 /var/www/ctl-board-site
rm -rf ~/ctl-board-dist
```

### Database backup (before any destructive migration)

```bash
# On the server:
PGPASSWORD=<password> pg_dump -h 127.0.0.1 -U ctl ctl_board > ~/backup_$(date +%Y%m%d).sql
```

## Never commit

- `.env` or `.env.production` — real secrets (session key, DB password, etc.)
- Files under `uploads/` — user-uploaded documents
- `CTL-Docs/` or any real board documents
- `*.zip`, `*.log`

All of these are listed in `.gitignore`.

## Project layout

```
app/
  routers/       HTTP layer — parse request, call service, return response
  services/      Business rules (agenda, votes, minutes, AI proposals)
  repositories/  All database access
  models/        SQLAlchemy models
  schemas/       Pydantic request/response shapes
  auth/          Sessions, 2-FA, permission checks
  ai/            llm_client.py + prompts (the only way to call the LLM)
  jobs/          RQ background jobs (import, AI, email)
  audit.py       Append-only audit log
alembic/
  versions/      Database migrations (additive only — never drop or rename)
docs/
  spec/          Feature specifications and acceptance criteria
  decisions/     Architecture decision records (ADRs)
  design/        Approved UI mockup
tickets/         Development tickets by week
```
