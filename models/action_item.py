"""Action items from approved minutes that their owner has marked done (spec 06: on approval,
action items appear on the owner's Home). The action items themselves live in the meeting's
live notes; a row here means "done"."""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class ActionItemDone(Base):
    __tablename__ = "action_items_done"

    meeting_id: Mapped[str] = mapped_column(
        String(256), ForeignKey("meetings.id", ondelete="CASCADE"), primary_key=True
    )
    action_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    done_by: Mapped[str] = mapped_column(String(32))
    done_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
