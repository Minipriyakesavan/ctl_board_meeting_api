"""Real voting (W5): same tally/outcome/view shape as demo.py's retired fictional MOTIONS,
now backed by Postgres via MotionRepository. Directors can change their vote until a motion
closes (repository upserts on recast), unlike the old demo's one-shot UI-only restriction.
"""

from __future__ import annotations

import os
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.models.motion import Motion
from app.repositories.motion_repository import MotionRepository

CHOICE_LABEL = {"for": "Approve", "against": "Reject", "abstain": "Abstain"}


def tz() -> ZoneInfo:
    return ZoneInfo(os.environ.get("APP_TIMEZONE", "America/New_York"))


def tally(votes: dict[str, str]) -> dict[str, int]:
    t = {"for": 0, "against": 0, "abstain": 0}
    for choice in votes.values():
        t[choice] += 1
    return t


def outcome(t: dict[str, int], quorum: int) -> str:
    """Per docs/spec/05-voting.md: 'Passed' / 'Not passed' / 'No quorum'."""
    if sum(t.values()) < quorum:
        return "No quorum"
    return "Passed" if t["for"] > t["against"] else "Not passed"


def motion_view(motion: Motion, votes: dict[str, str], persona_id: str) -> dict[str, object]:
    from app.roster import DIRECTORS, PERSONAS
    from app.routers.demo import _can_edit  # local: avoid import cycle

    t = tally(votes)
    voted_count = sum(t.values())
    is_dir = persona_id in DIRECTORS
    now = datetime.now(tz())
    closes_at = motion.closes_at.astimezone(tz())
    view: dict[str, object] = {
        "id": str(motion.id),
        "title": motion.title,
        "text": motion.text,
        "proposer": PERSONAS[motion.proposer]["name"],
        "seconder": PERSONAS[motion.seconder]["name"] if motion.seconder else "",
        "status": motion.status,
        "tally": t,
        "tally_rows": [
            {"label": "Approve", "n": t["for"], "fg": "#2E6B3A"},
            {"label": "Reject", "n": t["against"], "fg": "#A23B2A"},
            {"label": "Abstain", "n": t["abstain"], "fg": "#C98A2B"},
            {"label": "Not voted yet", "n": len(DIRECTORS) - voted_count, "fg": "#C4CAD3"},
        ],
        "voted_count": voted_count,
        "director_count": len(DIRECTORS),
        "quorum": f"{motion.quorum} of {len(DIRECTORS)}",
        "quorum_met": voted_count >= motion.quorum,
        "can_vote": motion.status == "open" and is_dir,
        "my_vote": CHOICE_LABEL.get(votes.get(persona_id, "")),
        "can_close": motion.status == "open" and _can_edit(persona_id),
        "can_open": False,  # a created motion is open immediately — kept for TS shape parity
        "who_voted": [
            {
                "name": PERSONAS[p]["name"],
                "voted": p in votes,
                "choice": CHOICE_LABEL.get(votes.get(p, "")),
                "at": "Voted" if p in votes else "",
            }
            for p in DIRECTORS
        ],
    }
    if motion.status == "closed":
        view["outcome"] = outcome(t, motion.quorum)
    else:
        view["closes"] = f"{closes_at:%A, %B} {closes_at.day}"  # %-d isn't portable on Windows
        view["closes_in_days"] = max(0, (closes_at.date() - now.date()).days)
    return view


def open_motion_for_home(db: Session, persona_id: str) -> dict[str, object] | None:
    from app.roster import DIRECTORS

    if persona_id not in DIRECTORS:
        return None
    repo = MotionRepository(db)
    open_motions = repo.get_open()
    if not open_motions:
        return None
    motion = open_motions[0]  # newest first
    votes = repo.get_votes(motion.id)
    view = motion_view(motion, votes, persona_id)
    return {
        "id": view["id"],
        "title": view["title"],
        "closes": view["closes"],
        "quorum": view["quorum"],
        "voted_count": view["voted_count"],
        "director_count": view["director_count"],
    }
