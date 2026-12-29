""" "Is this agenda okay?" (CR-01) — business rules.

When the chair publishes the agenda, everyone the invitation went to is asked, apart from the
chair and the secretary, who write it. "No" needs a reason, so the chair knows what to change.
A new version asks again. Only the chair and the secretary see the answers.
"""

from __future__ import annotations

from typing import Any

from app.services.agenda import EDITORS

MAX_REASON = 1000


class AgendaVoteError(Exception):
    def __init__(self, status_code: int, message: str):
        self.status_code, self.message = status_code, message


def asked(invited: set[str], invitation_sent: bool) -> set[str]:
    """Who is asked: the invited, once the invitation is sent, minus the agenda's writers."""
    return (invited - set(EDITORS)) if invitation_sent else set()


def check(vote: str, reason: str | None, confirmed: bool) -> tuple[str, str | None]:
    if vote not in ("yes", "no"):
        raise AgendaVoteError(400, "Choose Yes or No.")
    reason = " ".join((reason or "").split()) or None
    if vote == "no" and not reason:
        raise AgendaVoteError(400, "Write what should change in the agenda.")
    if reason and len(reason) > MAX_REASON:
        raise AgendaVoteError(400, f"Keep the reason under {MAX_REASON} characters.")
    if not confirmed:
        raise AgendaVoteError(400, "Tick the box to confirm first.")
    return vote, reason if vote == "no" else None


def results(asked_ids: set[str], votes: list[Any], names: dict[str, str]) -> dict[str, Any]:
    by = {v.user_id: v for v in votes}
    rows = [
        {
            "user_id": uid,
            "name": names.get(uid, uid),
            "vote": by[uid].vote if uid in by else None,
            "reason": by[uid].reason if uid in by else None,
        }
        for uid in sorted(asked_ids, key=lambda u: names.get(u, u))
    ]
    return {
        "yes": sum(r["vote"] == "yes" for r in rows),
        "no": sum(r["vote"] == "no" for r in rows),
        "waiting": sum(r["vote"] is None for r in rows),
        "rows": rows,
    }
