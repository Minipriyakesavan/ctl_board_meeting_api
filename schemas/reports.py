"""Request bodies for executive reports. JSON body, never the URL (summaries and reasons are
board content). Sizes are capped here and again in app/services/reports.py."""

from pydantic import BaseModel, Field


class SubmitReport(BaseModel):
    document_ids: list[int] = Field(default_factory=list, max_length=5)
    file_ids: list[int] = Field(default_factory=list, max_length=5)  # uploaded files
    summary: str = Field(default="", max_length=500)
    confirmed: bool = False
    # Who it goes to (the meeting page's "Send to"). Missing = the CEO and COO, as before.
    recipients: list[str] | None = Field(default=None, max_length=20)


class ReturnReport(BaseModel):
    reason: str = Field(max_length=500)


class SendPack(BaseModel):
    cover_file_id: int | None = None  # the consolidated report the CEO/COO uploaded
    cover_document_id: int | None = None  # or a document from the library
    note: str = Field(default="", max_length=500)
    confirmed: bool = False
    recipients: list[str] | None = Field(default=None, max_length=20)  # missing = the chair


class ImportedItem(BaseModel):
    title: str = Field(max_length=512)
    presenter: str = Field(max_length=256)
    minutes: int
    type: str


class ImportedItems(BaseModel):
    """The agenda items the chair ticked after uploading the agenda file."""

    items: list[ImportedItem] = Field(max_length=60)
    source: str | None = Field(default=None, max_length=150)


class AttachPaper(BaseModel):
    document_id: int | None = None  # from the document library
    file_id: int | None = None  # an uploaded report file
