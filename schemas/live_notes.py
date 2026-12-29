"""Request body for saving live notes. Sent as JSON, never in the URL, so board notes don't end
up in web server access logs (CLAUDE.md: never log document text). Sizes are capped here."""

from datetime import date

from pydantic import BaseModel, Field


class Decision(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    text: str = Field(max_length=2000)


class ActionItem(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    text: str = Field(max_length=1000)
    owner: str = Field(max_length=32)  # persona id
    due: date | None = None


class ItemNotes(BaseModel):
    notes: str = Field(default="", max_length=20000)
    decisions: list[Decision] = Field(default_factory=list, max_length=50)
    actions: list[ActionItem] = Field(default_factory=list, max_length=50)
    # Secretary records the outcome of this agenda item (voice/show-of-hands result).
    outcome: str | None = Field(default=None, pattern=r"^(approved|not_approved|postponed|na)$")  # na = N.A.
    # Persona IDs of those who said Aye (secretary records during meeting).
    ayes: list[str] = Field(default_factory=list, max_length=30)


class NotesData(BaseModel):
    attendance: list[str] = Field(default_factory=list, max_length=30)  # persona ids present
    items: dict[str, ItemNotes] = Field(default_factory=dict)  # key = agenda item id


class SaveNotes(BaseModel):
    version: int  # the version this save is based on
    data: NotesData
