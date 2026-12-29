"""All database access for agendas lives here (CLAUDE.md: never write SQL outside repositories/)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models.agenda import AgendaItem, AgendaVersion


class AgendaRepository:
    def __init__(self, db: Session):
        self.db = db

    # --- working copy -------------------------------------------------------------------------

    def list_items(self, meeting_id: str) -> list[AgendaItem]:
        stmt = select(AgendaItem).where(AgendaItem.meeting_id == meeting_id).order_by(AgendaItem.position)
        return list(self.db.execute(stmt).scalars())

    def get_item(self, meeting_id: str, item_id: int) -> AgendaItem | None:
        item = self.db.get(AgendaItem, item_id)
        return item if item is not None and item.meeting_id == meeting_id else None

    def add_item(
        self, meeting_id: str, title: str, presenter: str, minutes: int, item_type: str
    ) -> AgendaItem:
        last = self.db.scalar(
            select(func.coalesce(func.max(AgendaItem.position), -1)).where(
                AgendaItem.meeting_id == meeting_id
            )
        )
        item = AgendaItem(
            meeting_id=meeting_id,
            position=(last if last is not None else -1) + 1,
            title=title,
            presenter=presenter,
            minutes=minutes,
            item_type=item_type,
        )
        self.db.add(item)
        self.db.commit()
        self.db.refresh(item)
        return item

    def update_item(self, item: AgendaItem, title: str, presenter: str, minutes: int, item_type: str) -> None:
        item.title, item.presenter, item.minutes, item.item_type = title, presenter, minutes, item_type
        self.db.commit()

    def set_papers(self, item: AgendaItem, papers: list[dict[str, Any]]) -> None:
        item.papers = papers or None
        self.db.commit()

    def save_order(self, items: list[AgendaItem]) -> None:
        for position, item in enumerate(items):
            item.position = position
        self.db.commit()

    def delete_item(self, item: AgendaItem) -> None:
        meeting_id = item.meeting_id
        self.db.delete(item)
        self.db.flush()
        self.save_order(self.list_items(meeting_id))

    # --- published versions -------------------------------------------------------------------

    def list_versions(self, meeting_id: str) -> list[AgendaVersion]:
        stmt = (
            select(AgendaVersion)
            .where(AgendaVersion.meeting_id == meeting_id)
            .order_by(AgendaVersion.version)
        )
        return list(self.db.execute(stmt).scalars())

    def latest_version(self, meeting_id: str) -> AgendaVersion | None:
        stmt = (
            select(AgendaVersion)
            .where(AgendaVersion.meeting_id == meeting_id)
            .order_by(AgendaVersion.version.desc())
            .limit(1)
        )
        return self.db.execute(stmt).scalars().first()

    def get_version(self, meeting_id: str, version: int) -> AgendaVersion | None:
        stmt = select(AgendaVersion).where(
            AgendaVersion.meeting_id == meeting_id, AgendaVersion.version == version
        )
        return self.db.execute(stmt).scalars().first()

    def add_version(self, meeting_id: str, items: list[dict[str, Any]], published_by: str) -> AgendaVersion:
        latest = self.latest_version(meeting_id)
        version = AgendaVersion(
            meeting_id=meeting_id,
            version=(latest.version + 1) if latest else 1,
            items=items,
            published_by=published_by,
        )
        self.db.add(version)
        self.db.commit()
        self.db.refresh(version)
        return version

    # --- UAT reset ----------------------------------------------------------------------------

    def reset(self, meeting_id: str) -> None:
        self.db.execute(delete(AgendaVersion).where(AgendaVersion.meeting_id == meeting_id))
        self.db.execute(delete(AgendaItem).where(AgendaItem.meeting_id == meeting_id))
        self.db.commit()
