"""All database access for motions/votes lives here (CLAUDE.md: never write SQL outside
repositories/, never build SQL from strings).
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models.motion import Motion, MotionVote


class MotionRepository:
    def __init__(self, db: Session):
        self.db = db

    def create(
        self,
        title: str,
        text: str,
        proposer: str,
        seconder: str | None,
        meeting_label: str | None,
        closes_at: datetime,
        created_by: str,
    ) -> Motion:
        motion = Motion(
            title=title,
            text=text,
            proposer=proposer,
            seconder=seconder,
            meeting_label=meeting_label,
            closes_at=closes_at,
            created_by=created_by,
        )
        self.db.add(motion)
        self.db.commit()
        self.db.refresh(motion)
        return motion

    def get(self, motion_id: int) -> Motion | None:
        return self.db.get(Motion, motion_id)

    def list_all(self) -> list[Motion]:
        stmt = select(Motion).order_by(Motion.created_at.desc())
        return list(self.db.execute(stmt).scalars())

    def get_open(self) -> list[Motion]:
        stmt = select(Motion).where(Motion.status == "open").order_by(Motion.created_at.desc())
        return list(self.db.execute(stmt).scalars())

    def get_votes(self, motion_id: int) -> dict[str, str]:
        stmt = select(MotionVote).where(MotionVote.motion_id == motion_id)
        return {v.persona_id: v.choice for v in self.db.execute(stmt).scalars()}

    def upsert_vote(self, motion_id: int, persona_id: str, choice: str) -> None:
        """A director can change their vote until the motion closes — recasting updates the
        existing row instead of erroring, enforced by Postgres via the composite primary key.
        """
        stmt = insert(MotionVote).values(motion_id=motion_id, persona_id=persona_id, choice=choice)
        stmt = stmt.on_conflict_do_update(
            index_elements=["motion_id", "persona_id"],
            set_={"choice": choice, "voted_at": func.now()},
        )
        self.db.execute(stmt)
        self.db.commit()

    def close(self, motion: Motion) -> None:
        motion.status = "closed"
        motion.closed_at = datetime.now(motion.closes_at.tzinfo)
        self.db.commit()
