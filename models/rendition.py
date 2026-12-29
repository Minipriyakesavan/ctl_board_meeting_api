"""The original pages of a Word, PowerPoint or Excel file, converted to PDF once and kept, so the
viewer can show every document as it really looks. Keyed by the source file's sha256: a changed
file gets a new copy, an unchanged one is never converted twice. Stored in the database (not on
disk) so a deploy can't wipe it."""

from datetime import datetime

from sqlalchemy import DateTime, LargeBinary, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class DocumentRendition(Base):
    __tablename__ = "document_renditions"

    sha256: Mapped[str] = mapped_column(String(64), primary_key=True)
    pdf: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
