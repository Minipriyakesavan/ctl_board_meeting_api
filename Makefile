# Local dev without Docker (Docker Compose arrives in W0-02).
# Relative venv path: the repo path contains a space, so no absolute paths.
ifeq ($(OS),Windows_NT)
  PY := .venv/Scripts/python
else
  PY := .venv/bin/python
endif

# Only Postgres/Redis/MinIO/mailpit run in Docker (`docker compose up -d postgres redis minio
# mailpit`); the API itself runs locally via dev-local. .env's DATABASE_URL/CTL_DOCS_PATH point
# at Docker-internal hostnames (postgres:5432, /ctl-docs) that only resolve inside a container,
# so every local target below overrides them to host-reachable values.
#
# Postgres is on host port 5433, not 5432: a native Windows Postgres service already owns 5432
# on this machine, so a local process connecting to localhost:5432 would silently hit that
# instead of Docker's (see docker-compose.yml's postgres ports comment).
export DATABASE_URL := postgresql+psycopg://ctl:ctl@localhost:5433/ctl_board
export CTL_DOCS_PATH := ../CTL-Docs

.PHONY: install dev dev-local lint test check migrate seed ingest

install:
	python -m venv .venv && $(PY) -m pip install -e ".[dev]"

# Full stack in Docker, including the API itself.
dev:
	docker compose up --build

# API runs locally (uvicorn in this terminal); Postgres/Redis/MinIO/mailpit still in Docker.
dev-local:
	docker compose up -d postgres redis minio mailpit
	$(PY) -m alembic upgrade head
	$(PY) -m uvicorn app.main:app --reload --port 8000

lint:
	$(PY) -m ruff check . && $(PY) -m black --check . && $(PY) -m mypy

test:
	$(PY) -m pytest

check: lint test

migrate:
	$(PY) -m alembic upgrade head

seed:
	@echo "Seed data (10 personas) arrives in W1" && exit 1

# Ingest real CTL-Docs board papers: extract text, store per page, index for search (W2-03/05/06).
# Real files never enter Git or CI (W2-07) — CTL_DOCS_PATH (above) points straight at the
# sibling folder, never copied into this repo.
#
# OCR (tesseract) and legacy .doc (antiword) extraction need those binaries on PATH. antiword
# ships with Git Bash's mingw64 on Windows; tesseract does not — install it separately, or run
# ingest once via Docker (`docker compose exec api python -m app.jobs.ingest_documents`), which
# has both, then come back to dev-local. Already-ingested documents stay in Postgres either way.
ingest:
	$(PY) -m app.jobs.ingest_documents
