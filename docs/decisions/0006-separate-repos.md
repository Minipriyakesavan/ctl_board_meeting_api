# Two repositories: ctl-board-api and ctl-board-ui

Status: accepted (November 2026)

The project owner keeps API and UI in separate repositories, matching CTL's other projects
(ctl-ai-api / ctl-ai-ui). Specs and tickets still say `api/` and `web/`:
read `api/` as the root of **ctl-board-api** and `web/` as the root of **ctl-board-ui**.

- ctl-board-api holds the backend, Docker Compose for backend services, tickets/, and .env.example.
- ctl-board-ui holds the frontend. It expects the API on http://localhost:8000 (Vite proxies `/api`).
- docs/ is copied into both. A spec change must land in both repositories in the same week.
