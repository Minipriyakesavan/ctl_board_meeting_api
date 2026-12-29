"""Meeting invitations, "save the date" calendar files, RSVPs and the board message log.

Everything is kept in the app; email is a copy. Until the server's email is set up (SMTP_HOST /
SMTP_FROM), each person's copy is recorded as "not emailed yet" and the message still shows in
the app. The calendar file is METHOD:PUBLISH: Outlook adds the event without its own
Accept/Decline buttons, so answers come through the app's Yes / No / Maybe instead.
"""

from __future__ import annotations

import os
import re
from collections.abc import Sequence
from datetime import date, datetime, timedelta
from typing import Any
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from app.models.meeting import Meeting
from app.models.user import User
from app.services import mailer

ANSWERS = ("yes", "no", "maybe")
ANSWER_WORDS = {"yes": "Yes, I will attend", "no": "No, I can't attend", "maybe": "Maybe"}
DEFAULT_LENGTH_MINUTES = 240  # board meetings run 1 PM to 5 PM
DINNER_LENGTH_MINUTES = 120
KINDS = ("invitation", "change", "note", "rsvp")
MODES = ("in_person", "virtual")
MODE_WORDS = {"in_person": "In person", "virtual": "Virtual"}
EMAIL_RE = re.compile(r"^[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+$")
MAX_GUESTS = 30
MAX_FILES = 10
# ponytail: one email carries every file, and base64 adds a third. 15 MB of files stays under
# SendGrid's 30 MB message limit; files are emailed one person at a time inside the request.
MAX_ATTACH_BYTES = 15 * 1024 * 1024


class InviteError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def app_url() -> str:
    return os.environ.get("APP_URL", "https://ctlai.ctleng.com/ctl-board/")


def _tz() -> ZoneInfo:
    return ZoneInfo(os.environ.get("APP_TIMEZONE", "America/New_York"))


def _at(d: date, hhmm: str) -> datetime:
    h, m = (int(x) for x in hhmm.split(":"))
    return datetime(d.year, d.month, d.day, h, m, tzinfo=_tz())


def clock(hhmm: str) -> str:
    h, m = (int(x) for x in hhmm.split(":"))
    return f"{(h % 12) or 12}:{m:02d} {'AM' if h < 12 else 'PM'}"


def long_date(d: date) -> str:
    return f"{d:%A}, {d:%B} {d.day}, {d.year}"


def when_line(meeting: Meeting) -> str:
    out = f"{long_date(meeting.meeting_date)} at {clock(meeting.start_time)}"
    if meeting.location:
        out += f", {meeting.location}"
    return out


def dinner_line(meeting: Meeting) -> str | None:
    if not meeting.dinner_time and not meeting.dinner_location:
        return None
    parts = [clock(meeting.dinner_time) if meeting.dinner_time else "", meeting.dinner_location or ""]
    return "Dinner: " + " at ".join(p for p in parts if p)


def check_time(value: str | None) -> str | None:
    if value in (None, ""):
        return None
    try:
        h, m = (int(x) for x in str(value).split(":"))
    except ValueError as e:
        raise InviteError(400, "Write the dinner time like 18:30.") from e
    if not (0 <= h < 24 and 0 <= m < 60):
        raise InviteError(400, "Write the dinner time like 18:30.")
    return f"{h:02d}:{m:02d}"


def check_dinner(place: str | None, time: str | None) -> tuple[str | None, str | None]:
    """A dinner place needs its time (the invitation and the calendar entry give both)."""
    place = (place or "").strip() or None
    time = check_time(time)
    if place and not time:
        raise InviteError(400, "Choose the dinner time, or leave the dinner place empty.")
    return place, time


def check_answer(value: str | None, what: str, required: bool = True) -> str | None:
    if value is None and not required:
        return None
    if value not in ANSWERS:
        raise InviteError(400, f"Choose Yes, No or Maybe for the {what}.")
    return value


def check_mode(attending: str, mode: str | None) -> str | None:
    """In person or virtual is asked only when the member says yes; otherwise nothing is kept."""
    if attending != "yes":
        return None
    if mode not in MODES:
        raise InviteError(400, "Choose In person or Virtual.")
    return mode


# --- recipients and attachments ------------------------------------------------------------------
def check_emails(raw: list[str]) -> list[str]:
    """Guest addresses: trimmed, lower case, no repeats. Says which one is wrong."""
    out: list[str] = []
    for item in raw:
        email = item.strip().lower()
        if not email:
            continue
        if len(email) > 254 or not EMAIL_RE.match(email):
            raise InviteError(400, f"“{item.strip()}” is not an email address. Check it and try again.")
        if email not in out:
            out.append(email)
    if len(out) > MAX_GUESTS:
        raise InviteError(400, f"Send to at most {MAX_GUESTS} guest email addresses at a time.")
    return out


def pick_people(
    everyone: list[User], sender_id: str, to: str, user_ids: list[str], guest_emails: list[str]
) -> tuple[list[User], list[str]]:
    """Members to send to and the guest addresses left over. A guest address that belongs to a
    board member sends to that member instead (they read it in the app as well)."""
    if to not in ("all", "selected"):
        raise InviteError(400, "Choose all board members or selected members.")
    others = [u for u in everyone if u.id != sender_id]
    if to == "all":
        members = others
    else:
        unknown = set(user_ids) - {u.id for u in others}
        if unknown:
            raise InviteError(400, "One of the chosen members is not on the board. Choose again.")
        members = [u for u in others if u.id in user_ids]
    by_email = {(u.email or "").lower(): u for u in everyone if u.email}
    guests = []
    for email in guest_emails:
        member = by_email.get(email)
        if member is None:
            guests.append(email)
        elif member.id != sender_id and member not in members:
            members.append(member)
    if not members and not guests:
        raise InviteError(400, "Choose at least one board member or add a guest email address.")
    return members, guests


def check_files(files: list[tuple[str | None, bytes]]) -> list[tuple[str, str, bytes]]:
    """(name, content type, data) for each attachment. Same file types as board reports."""
    from app.services import reports  # noqa: PLC0415 — reports imports a lot; only needed here

    if len(files) > MAX_FILES:
        raise InviteError(400, f"Attach at most {MAX_FILES} files.")
    if sum(len(d) for _, d in files) > MAX_ATTACH_BYTES:
        raise InviteError(
            413,
            f"The files add up to more than {MAX_ATTACH_BYTES // (1024 * 1024)} MB, too much "
            "for an email. Remove a file or send a smaller copy.",
        )
    out = []
    try:
        for name, data in files:
            clean = reports.clean_filename(name)
            out.append((clean, reports.check_upload(clean, data), data))
    except reports.ReportError as e:
        raise InviteError(e.status_code, e.message) from e
    return out


# --- calendar file ----------------------------------------------------------------------------
def _utc(dt: datetime) -> str:
    return dt.astimezone(ZoneInfo("UTC")).strftime("%Y%m%dT%H%M%SZ")


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _fold(line: str) -> str:
    """RFC 5545: lines over 75 octets continue on the next line after a space."""
    out, raw = [], line.encode()
    while len(raw) > 75:
        cut = 75
        while (raw[cut] & 0xC0) == 0x80:  # don't split a UTF-8 character
            cut -= 1
        out.append(raw[:cut].decode())
        raw = b" " + raw[cut:]
    out.append(raw.decode())
    return "\r\n".join(out)


def _event(
    uid: str, seq: int, start: datetime, minutes: int, summary: str, where: str | None, about: str
) -> list[str]:
    lines = [
        "BEGIN:VEVENT",
        f"UID:{uid}",
        f"SEQUENCE:{seq}",
        f"DTSTAMP:{_utc(datetime.now(ZoneInfo('UTC')))}",
        f"DTSTART:{_utc(start)}",
        f"DTEND:{_utc(start + timedelta(minutes=minutes))}",
        f"SUMMARY:{_escape(summary)}",
        f"DESCRIPTION:{_escape(about)}",
    ]
    if where:
        lines.append(f"LOCATION:{_escape(where)}")
    return [*lines, "END:VEVENT"]


def calendar_file(meeting: Meeting, length_minutes: int | None = None) -> bytes:
    seq = meeting.calendar_sequence or 0
    about = f"CTL Engineering board meeting. Agenda and papers: {app_url()}"
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//CTL Engineering//Board Meeting//EN",
        "METHOD:PUBLISH",
        "CALSCALE:GREGORIAN",
        *_event(
            f"{meeting.id}@ctl-board",
            seq,
            _at(meeting.meeting_date, meeting.start_time),
            length_minutes or DEFAULT_LENGTH_MINUTES,
            meeting.title,
            meeting.location,
            about,
        ),
    ]
    if meeting.dinner_time:
        lines += _event(
            f"{meeting.id}-dinner@ctl-board",
            seq,
            _at(meeting.meeting_date, meeting.dinner_time),
            DINNER_LENGTH_MINUTES,
            f"Board dinner — {meeting.title}",
            meeting.dinner_location,
            "Board dinner after the meeting.",
        )
    lines.append("END:VCALENDAR")
    return ("\r\n".join(_fold(line) for line in lines) + "\r\n").encode()


def google_link(meeting: Meeting, length_minutes: int | None = None) -> str:
    start = _at(meeting.meeting_date, meeting.start_time)
    end = start + timedelta(minutes=length_minutes or DEFAULT_LENGTH_MINUTES)
    q = {
        "action": "TEMPLATE",
        "text": meeting.title,
        "dates": f"{_utc(start)}/{_utc(end)}",
        "details": f"CTL Engineering board meeting. Agenda and papers: {app_url()}",
        "location": meeting.location or "",
    }
    return "https://calendar.google.com/calendar/render?" + urlencode(q)


# --- message texts ------------------------------------------------------------------------------
def invitation(meeting: Meeting, sender: str, note: str) -> tuple[str, str]:
    lines = [f"You are invited to the {meeting.title}.", "", when_line(meeting)]
    if dinner := dinner_line(meeting):
        lines.append(dinner)
    if note.strip():
        lines += ["", note.strip()]
    lines += [
        "",
        "Please open the board app to say whether you will attend"
        + (" the meeting and the dinner" if dinner else "")
        + ", and to save the date to your calendar:",
        app_url(),
        "",
        sender,
    ]
    return f"Invitation: {meeting.title} — {long_date(meeting.meeting_date)}", "\n".join(lines)


def guest_invitation(meeting: Meeting, sender: str, note: str) -> str:
    """The same invitation for someone without an account: they answer by replying."""
    lines = [f"You are invited to the {meeting.title}.", "", when_line(meeting)]
    if dinner := dinner_line(meeting):
        lines.append(dinner)
    if note.strip():
        lines += ["", note.strip()]
    lines += [
        "",
        "Please reply to this email to say whether you will attend, in person or virtually. "
        "The attached calendar file adds the meeting to your calendar.",
        "",
        sender,
    ]
    return "\n".join(lines)


def guest_text(body: str) -> str:
    """A board message as a guest gets it: without the link to an app they cannot sign in to."""
    return body.split("\n\nRead this in the board app:", 1)[0]


def changes(before: dict[str, Any], meeting: Meeting) -> list[str]:
    """What changed, in plain sentences; empty when nothing the board needs to know changed."""
    out = []
    if before["date"] != meeting.meeting_date or before["start"] != meeting.start_time:
        out.append(
            f"The meeting moves from {long_date(before['date'])} at {clock(before['start'])} "
            f"to {long_date(meeting.meeting_date)} at {clock(meeting.start_time)}."
        )
    if (before["location"] or "") != (meeting.location or ""):
        out.append(f"The meeting place is now {meeting.location or 'to be confirmed'}.")
    if (before["dinner_time"], before["dinner_location"]) != (meeting.dinner_time, meeting.dinner_location):
        out.append(dinner_line(meeting) or "There is no board dinner now.")
    return out


def change_notice(meeting: Meeting, what: list[str], sender: str, guest: bool = False) -> tuple[str, str]:
    """guest: the copy for someone without an account, who updates their calendar from the file."""
    ending = (
        ["The attached calendar file updates the meeting in your calendar."]
        if guest
        else ["Please open the board app to acknowledge this change and update your calendar:", app_url()]
    )
    body = "\n".join(
        [
            f"There is a change to the {meeting.title}:",
            "",
            *what,
            "",
            when_line(meeting),
            *([d] if (d := dinner_line(meeting)) else []),
            "",
            *ending,
            "",
            sender,
        ]
    )
    return f"Change: {meeting.title}", body


def rsvp_confirmation(
    meeting: Meeting, name: str, attending: str, dinner: str | None, mode: str | None = None
) -> tuple[str, str]:
    lines = [f"Dear {name},", "", f"Thank you. Your answer for the {meeting.title} is saved:", ""]
    lines.append(f"Meeting: {ANSWER_WORDS[attending]}" + (f" ({MODE_WORDS[mode]})" if mode else ""))
    if dinner:
        lines.append(f"Dinner: {ANSWER_WORDS[dinner]}")
    lines += ["", when_line(meeting)]
    if d := dinner_line(meeting):
        lines.append(d)
    lines += ["", "You can change your answer in the board app at any time:", app_url()]
    return f"Your answer: {meeting.title}", "\n".join(lines)


# --- delivery -----------------------------------------------------------------------------------
Files = Sequence[tuple[str, str, bytes]]


def _mail(to: str | None, subject: str, body: str, calendar: bytes | None, files: Files) -> str:
    if not mailer.is_configured():
        return "not_set_up"
    if not to:
        return "no_email"
    try:
        mailer.send(to, subject, body, calendar, files)
        return "sent"
    except mailer.MailError:
        return "failed"


def deliver(
    people: list[User], subject: str, body: str, calendar: bytes | None = None, files: Files = ()
) -> dict[str, str]:
    """Email each person a copy. Returns user id -> what happened; never raises."""
    # ponytail: sent one by one inside the request; ~11 people is fine. Move to the RQ email job
    # if the board grows or the mail server gets slow.
    return {p.id: _mail(p.email, subject, body, calendar, files) for p in people}


def deliver_guests(
    emails: list[str], subject: str, body: str, calendar: bytes | None = None, files: Files = ()
) -> dict[str, str]:
    """Guests have no account: email is the only copy. Returns email -> what happened."""
    return {e: _mail(e, subject, body, calendar, files) for e in emails}


def email_summary(statuses: dict[str, str], guests: dict[str, str] | None = None) -> str:
    sent = sum(1 for s in statuses.values() if s == "sent")
    total = len(statuses)
    if not total:
        out = ""
    elif all(s == "not_set_up" for s in statuses.values()):
        out = (
            "Everyone can read it in the app. It was not emailed, "
            "because email is not set up on the server yet."
        )
    elif sent == total:
        out = f"Everyone can read it in the app, and it was emailed to all {total}."
    else:
        out = (
            f"Everyone can read it in the app. It was emailed to {sent} of {total}; "
            "the rest have no working email address."
        )
    if guests:
        g_sent = sum(1 for s in guests.values() if s == "sent")
        n = len(guests)
        word = "guest" if n == 1 else "guests"
        if g_sent == n:
            line = f"It was emailed to the {n} {word}" + (" as well." if total else ".")
        else:
            line = f"Only {g_sent} of the {n} {word} could be emailed" + (
                ", because email is not set up on the server yet."
                if all(s == "not_set_up" for s in guests.values())
                else "; check their addresses."
            )
        out = f"{out} {line}".strip()
    return out
