from pydantic import BaseModel, Field


class PersonalNotesData(BaseModel):
    general: str = Field(default="", max_length=20000)
    items: dict[str, str] = Field(default_factory=dict, max_length=100)


class SavePersonalNotes(BaseModel):
    version: int
    data: PersonalNotesData
