"""Files an executive uploads for their report (spec 10, CR-01).

Stored in PostgreSQL for UAT (no MinIO or server folder on ctlai yet) — see the CR-01 decision
note. Deliberately NOT in `documents`/`document_chunks`: uploaded reports never enter the
document library, search or the assistant, and are only downloadable by the people spec 10
allows. All access goes through app/repositories/report_file_repository.py, so the store can
move to MinIO later without touching the rest of the app.
"""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, LargeBinary, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class ReportFile(Base):
    __tablename__ = "report_files"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    meeting_id: Mapped[str] = mapped_column(String(256), ForeignKey("meetings.id", ondelete="CASCADE"))
    uploaded_by: Mapped[str] = mapped_column(String(32))  # persona id of the executive
    filename: Mapped[str] = mapped_column(String(200))
    content_type: Mapped[str] = mapped_column(String(128))
    size: Mapped[int] = mapped_column(Integer)
    data: Mapped[bytes] = mapped_column(LargeBinary)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
