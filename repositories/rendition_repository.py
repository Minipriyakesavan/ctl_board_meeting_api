from sqlalchemy.orm import Session

from app.models.rendition import DocumentRendition


class RenditionRepository:
    def __init__(self, db: Session):
        self.db = db

    def get(self, sha256: str) -> bytes | None:
        row = self.db.get(DocumentRendition, sha256)
        return row.pdf if row else None

    def save(self, sha256: str, pdf: bytes) -> None:
        if self.db.get(DocumentRendition, sha256) is None:
            self.db.add(DocumentRendition(sha256=sha256, pdf=pdf))
            self.db.commit()
