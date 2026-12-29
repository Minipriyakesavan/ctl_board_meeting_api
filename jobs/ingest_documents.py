"""Walks CTL_DOCS_PATH, extracts text per file (W2-03), stores page-level chunks in Postgres
with a full-text search column (W2-05). Idempotent by SHA-256 (W2-06) — run with `make ingest`.

Real files never enter Git or CI (W2-07): this only ever reads from the read-only mount.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

from app.audit import write_audit
from app.database import get_sessionmaker
from app.repositories.document_repository import DocumentRepository
from app.services.document_extraction import extract_text

SKIP_NAMES = {"Thumbs.db"}
ALLOWED_SUFFIXES = {".pdf", ".docx", ".doc", ".pptx", ".xlsx", ".xls", ".msg"}


def _should_skip(path: Path) -> bool:
    # ~$... are Office's own lock files for a currently-open document, not real content.
    if path.name in SKIP_NAMES or path.name.startswith("~$"):
        return True
    return path.suffix.lower() not in ALLOWED_SUFFIXES


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def run(root: Path | None = None) -> dict[str, int]:
    root = root or Path(os.environ["CTL_DOCS_PATH"])
    db = get_sessionmaker()()
    repo = DocumentRepository(db)
    counts = {"indexed": 0, "unchanged": 0, "failed": 0}
    try:
        for path in sorted(p for p in root.rglob("*") if p.is_file()):
            if _should_skip(path):
                continue
            relative_path = str(path.relative_to(root))
            sha = _sha256(path)

            existing = repo.get_by_relative_path(relative_path)
            if existing and existing.status == "indexed" and existing.sha256 == sha:
                counts["unchanged"] += 1
                continue

            doc = repo.upsert_pending(
                relative_path=relative_path, filename=path.name, meeting=path.parent.name, sha256=sha
            )
            try:
                pages = extract_text(path)
                if not pages:
                    raise ValueError("No text extracted")
                repo.replace_chunks(doc, pages)
                counts["indexed"] += 1
            except Exception as e:
                # Exception message only (library errors are structural, e.g. "BadZipFile") —
                # never the document's own content (CLAUDE.md: never log document text).
                repo.mark_failed(doc, f"{type(e).__name__}: {e}"[:500])
                counts["failed"] += 1
    finally:
        db.close()

    write_audit(
        actor="system",
        action="documents.ingest",
        target="documents",
        sentence=(
            f"Ingest added {counts['indexed']} board documents "
            f"({counts['unchanged']} unchanged, {counts['failed']} failed)"
        ),
    )
    return counts


if __name__ == "__main__":
    from dotenv import load_dotenv

    # So `python -m app.jobs.ingest_documents` run directly still finds DATABASE_URL/
    # CTL_DOCS_PATH. Only here, not at module level — tests import run() with their own env.
    load_dotenv()
    print(f"Ingest complete: {run()}")
