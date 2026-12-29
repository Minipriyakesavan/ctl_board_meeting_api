"""Audit log. Every data change must call write_audit with a plain sentence
("Priya Shah approved the Q3 2026 minutes"). Per docs/spec/00-overview.md, the audit log is
append-only and never deleted.
"""

from app.database import get_sessionmaker
from app.models.audit import AuditLog


def write_audit(actor: str, action: str, target: str, sentence: str) -> None:
    db = get_sessionmaker()()
    try:
        db.add(AuditLog(actor=actor, action=action, target=target, sentence=sentence))
        db.commit()
    finally:
        db.close()
