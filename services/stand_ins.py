"""Leave & stand-in (CR-01) — business rules.

Only the board secretary uses this: the secretary takes the live notes for the minutes, so when
they can't attend a meeting they name a board member to stand in and take the notes. The stand-in is told,
takes notes in their own account ("My notes") and can send them to the secretary. Nothing else:
the stand-in does not vote for the secretary, count toward quorum or see the minutes before others.
"""

from __future__ import annotations

from typing import Any

SECRETARY = "sec"
SEES_ALL = ("chair", "sec")  # who sees the leave recorded for a meeting


class StandInError(Exception):
    def __init__(self, status_code: int, message: str):
        self.status_code, self.message = status_code, message


def can_assign(actor_id: str, member_id: str) -> bool:
    return actor_id == SECRETARY and member_id == SECRETARY


def check(
    actor_id: str,
    member_id: str,
    stand_in_id: str,
    names: dict[str, str],
    on_leave: set[str],
    standing_in: set[str],
) -> None:
    """names: the active board; on_leave / standing_in: for this meeting, apart from member_id."""
    if not can_assign(actor_id, member_id):
        raise StandInError(403, "Only the board secretary names a stand-in, for themselves.")
    if member_id not in names or stand_in_id not in names:
        raise StandInError(400, "Choose a board member from the list.")
    if member_id == stand_in_id:
        raise StandInError(400, "Choose someone else to stand in.")
    if stand_in_id in on_leave:
        raise StandInError(
            409, f"{names[stand_in_id]} can’t attend this meeting either. Choose someone else."
        )
    if member_id in standing_in:
        raise StandInError(
            409,
            f"{names[member_id]} stands in for someone else at this meeting. "
            "Choose another stand-in for them first.",
        )


def notice(meeting_title: str, when: str, member: str, stand_in: str, by: str) -> tuple[str, str]:
    subject = f"You are standing in for {member} at the {meeting_title}"
    who = "" if by == member else f" {by} arranged this."
    body = (
        f"{member} can’t attend the {meeting_title} ({when}) and asked you to stand in.{who}\n\n"
        "Please attend, take notes in “My notes” on the meeting page, and when you are done press "
        "“Send my notes to the secretary”.\n\n"
        f"Standing in means taking notes only: you do not vote for {member}."
    )
    return subject, body


def member_notice(meeting_title: str, stand_in: str, by: str) -> tuple[str, str]:
    subject = f"{by} recorded that you can’t attend the {meeting_title}"
    body = (
        f"{by} recorded that you can’t attend the {meeting_title}. {stand_in} stands in and takes "
        "notes for you.\n\nIf that is wrong, answer Yes on the meeting page."
    )
    return subject, body


def notes_message(
    meeting_title: str, stand_in: str, members: list[str], data: dict[str, Any], titles: dict[str, str]
) -> tuple[str, str]:
    """The stand-in's notes as a message to the secretary. Raises if there is nothing to send."""
    parts: list[str] = []
    if (data.get("general") or "").strip():
        parts.append(f"General notes\n{data['general'].strip()}")
    for key, text in (data.get("items") or {}).items():
        if (text or "").strip():
            parts.append(f"{titles.get(str(key), 'Further notes')}\n{text.strip()}")
    if not parts:
        raise StandInError(
            400, "Your notes for this meeting are empty. Write and save them in “My notes” first."
        )
    subject = f"Notes from {stand_in} for the {meeting_title}"
    body = f"{stand_in} took these notes standing in for {', '.join(members)}.\n\n" + "\n\n".join(parts)
    return subject, body
