import os

from dotenv import load_dotenv

# Loads .env into the environment if a variable isn't already set there — so `uvicorn
# app.main:app` run directly (no Docker, no manual `set`/`export`) still picks up LLM_BASE_URL
# etc. Values already set in the shell (e.g. a local DATABASE_URL override) take precedence.
load_dotenv()

from fastapi import FastAPI  # noqa: E402 — must follow load_dotenv()
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402

from app.routers import (  # noqa: E402
    action_items,
    agenda,
    assistant,
    assistant_reports,
    communications,
    demo,
    document_notes,
    documents_real,
    live_notes,
    meetings_real,
    minutes_approval,
    motions,
    personal_notes,
    reports,
    scheduled_meetings,
    stand_ins,
    users,
)

app = FastAPI(title="CTL Board Meeting API")

# Dev: the Vite dev server runs on a different port, so CORS must be allowed for it explicitly.
# Production: nginx serves the frontend and proxies /api on the *same* origin (nginx.conf), so
# this middleware is never actually hit there — ALLOWED_ORIGIN only matters for a split-origin
# deployment (see ctl-board-ui/.env.production.example).
app.add_middleware(
    CORSMiddleware,
    allow_origins=[os.environ.get("ALLOWED_ORIGIN", "http://localhost:5173")],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(demo.router)
app.include_router(assistant.router)
app.include_router(assistant_reports.router)
app.include_router(documents_real.router)
app.include_router(meetings_real.router)
app.include_router(motions.router)
app.include_router(minutes_approval.router)
app.include_router(agenda.router)
app.include_router(live_notes.router)
app.include_router(reports.router)
app.include_router(action_items.router)
app.include_router(scheduled_meetings.router)
app.include_router(personal_notes.router)
app.include_router(users.router)
app.include_router(communications.router)
app.include_router(stand_ins.router)
app.include_router(document_notes.router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
