"""Request bodies for invitations, RSVPs and board messages (JSON body, never the URL).
With attached files, the same JSON comes as the "payload" field of a multipart form."""

from typing import Literal

from pydantic import BaseModel, Field


class Recipients(BaseModel):
    to: Literal["all", "selected"] = "all"  # all board members, or only user_ids
    user_ids: list[str] = Field(default_factory=list, max_length=100)
    external: list[str] = Field(default_factory=list, max_length=100)  # guest email addresses


class SendInvitation(Recipients):
    note: str = Field(default="", max_length=2000)
    confirmed: bool = False


class Rsvp(BaseModel):
    attending: str
    dinner: str | None = None
    mode: str | None = None  # in_person | virtual, asked when attending is yes


class NewMessage(Recipients):
    meeting_id: str | None = Field(default=None, max_length=256)
    subject: str = Field(min_length=1, max_length=256)
    body: str = Field(min_length=1, max_length=5000)
    needs_ack: bool = False
    confirmed: bool = False
