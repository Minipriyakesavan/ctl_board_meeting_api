# Week 0 — setup (9–13 Nov)

Give Claude Code one ticket at a time. Each cites its spec.

## W0-01 Repository skeleton
Create `api/` (FastAPI app with /health), `web/` (Vite React TS app showing the CTL header), Makefile targets from CLAUDE.md, .editorconfig, pre-commit (ruff, black, mypy, eslint, prettier).
Done when: `make dev` serves both; `make check` passes.

## W0-02 Docker Compose dev stack
Services: api, web, worker, postgres:16, redis, minio, mailpit (dev email). Healthchecks. .env.example.
Done when: `make dev` from a fresh clone works with no manual steps.

## W0-03 CI pipeline
GitHub Actions: lint, type check, pytest (with Postgres service), vitest, Playwright smoke test, gitleaks, pip-audit, npm audit. Cache dependencies.
Done when: a PR shows all checks; a failing test blocks merge.

## W0-04 Design foundation
Self-host Montserrat and Source Serif 4. Shared components in `web/src/ui/`: Button, Card, StatusPill, ConfirmCheckbox, PersonaBanner, PageHeader. Storybook-style demo page at /dev/ui.
Done when: components match docs/design/ at 1280px and 768px; Vitest covers ConfirmCheckbox gating.

## W0-05 llm_client stub
`api/app/ai/llm_client.py` with `complete(messages, schema=None)` against an OpenAI-compatible URL from env. Timeouts, retries, JSON-schema validation, no logging of content. Fake client for tests.
Done when: unit tests pass with the fake; a manual script calls local Ollama gemma4.

## W0-06 Staging deploy
Compose file for staging/production, Nginx with TLS, nightly pg_dump + MinIO backup script, restore script.
Done when: an empty app deploys to the staging server and a restore drill succeeds.
