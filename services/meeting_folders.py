"""Each scheduled meeting has one folder on the Documents page, named like the CTL-Docs folders
("1st Board Meeting February 17 2027", filed under 2027). If CTL-Docs already has a folder for
that date, the meeting uses that folder's name, so its papers and the uploads sit together.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import date

from sqlalchemy.orm import Session

from app.models.meeting import Meeting, MeetingFolder
from app.repositories.document_repository import DocumentRepository
from app.repositories.meeting_folder_repository import MeetingFolderRepository
from app.repositories.meeting_repository import MeetingRepository
from app.services.real_meetings import parse_meeting_folder

_NTH = re.compile(r"^\s*(\d+)\s*(?:st|nd|rd|th)\b", re.IGNORECASE)


def nth(n: int) -> str:
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def pick_name(title: str, when: date, scheduled: Iterable[date], folders: Iterable[str]) -> str:
    """The folder name for a meeting on `when`. Pure, so the migration can use it too.
    scheduled: dates of the app's meetings; folders: CTL-Docs folder names."""
    folders = list(folders)
    for f in folders:
        m = parse_meeting_folder(f)
        if m is not None and m.when == when:
            return f  # CTL-Docs already has this meeting's folder
    if match := _NTH.match(title):
        number = int(match.group(1))
    else:  # its place among the year's meetings
        dates = {d for d in scheduled if d.year == when.year} | {when}
        dates |= {m.when for f in folders if (m := parse_meeting_folder(f)) and m.when.year == when.year}
        number = sorted(dates).index(when) + 1
    return f"{nth(number)} Board Meeting {when:%B} {when.day} {when.year}"


def _name_for(db: Session, meeting: Meeting) -> str:
    scheduled = [m.meeting_date for m in MeetingRepository(db).list_all()]
    return pick_name(meeting.title, meeting.meeting_date, scheduled, DocumentRepository(db).folder_names())


def ensure_folder(db: Session, meeting: Meeting) -> tuple[MeetingFolder, bool]:
    """The meeting's folder, made if it is missing. (folder, created). Never makes a second one."""
    repo = MeetingFolderRepository(db)
    existing = repo.get(meeting.id)
    if existing is not None:
        return existing, False
    return repo.add(meeting.id, _name_for(db, meeting), meeting.meeting_date.year)


def follow_date(db: Session, meeting: Meeting) -> str | None:
    """After a date change: rename the folder to the new date, unless CTL-Docs already files
    papers under the old name (then the name stays, so they stay together)."""
    repo = MeetingFolderRepository(db)
    row = repo.get(meeting.id)
    if row is None or row.name in DocumentRepository(db).folder_names():
        return None
    name = _name_for(db, meeting)
    if name == row.name:
        return None
    old = row.name
    repo.rename(row, name, meeting.meeting_date.year)
    return old
