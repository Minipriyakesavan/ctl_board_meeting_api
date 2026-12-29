from datetime import datetime

from pydantic import BaseModel


class MotionCreate(BaseModel):
    title: str
    text: str
    proposer: str
    seconder: str | None = None
    meeting_label: str | None = None
    closes_at: datetime
    confirmed: bool
