"""CR-01: the chair approves the minutes (docs/spec/06-minutes.md, CR-01 section).

One row per real meeting whose minutes go through the secretary -> chair approval step. No row
means "draft, not yet sent". meeting_id is the real meeting's slug (app/services/real_meetings.py)
— not a foreign key, real meetings are derived from CTL-Docs folder names, not stored.
"""

from datetime import datetime

from sqlalchemy import DateTime, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class MinutesApproval(Base):
    __tablename__ = "minutes_approvals"

    meeting_id: Mapped[str] = mapped_column(String(256), primary_key=True)
    status: Mapped[str] = mapped_column(String(16), default="draft")  # draft|with_chair|approved
    return_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_by: Mapped[str] = mapped_column(String(32))  # persona id
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
