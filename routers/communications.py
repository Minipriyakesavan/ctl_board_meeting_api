"""HTTP only (CLAUDE.md): invitations, save the date, RSVPs, and the board message log.
Rules and texts in app/services/invitations.py; database access in the repositories.
The chair and secretary send; everyone signed in reads, answers and acknowledges.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, TypeVar
from urllib.parse import quote

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session
from starlette.datastructures import UploadFile as StarletteUpload

from app.audit import write_audit
from app.clock import today
from app.database import get_db
from app.models.meeting import Meeting
from app.models.message import Message
from app.models.user import User
from app.repositories.agenda_repository import AgendaRepository
from app.repositories.agenda_vote_repository import AgendaVoteRepository
from app.repositories.meeting_repository import MeetingRepository
from app.repositories.message_repository import MessageRepository
from app.repositories.stand_in_repository import StandInRepository
from app.repositories.user_repository import UserRepository
from app.routers.demo import _persona
from app.schemas.communications import NewMessage, Rsvp, SendInvitation
from app.services import agenda as agenda_svc
from app.services import agenda_votes, governance, mailer
from app.services import esop_material as esop_material_svc
from app.services import invitations as svc
from app.services.minutes_approval import board_cycle_enabled

router = APIRouter()
SENDERS = ("chair", "sec")
B = TypeVar("B", bound=BaseModel)


def _now() -> datetime:
    return datetime.now(timezone.utc)  # noqa: UP017 — the server runs Python 3.10


def _signed_in(demo_persona: str | None) -> dict[str, Any]:
    persona = _persona(demo_persona)
    if not board_cycle_enabled():
        raise HTTPException(status_code=404, detail="Not found")
    return persona


def _sender(demo_persona: str | None) -> dict[str, Any]:
    persona = _signed_in(demo_persona)
    if persona["id"] not in SENDERS:
        raise HTTPException(status_code=403, detail="Only the board chair or secretary can send this.")
    return persona


def _meeting(db: Session, meeting_id: str) -> Meeting:
    meeting = MeetingRepository(db).get(meeting_id)
    if meeting is None:
        raise HTTPException(status_code=404, detail="Meeting not found.")
    return meeting


def _run(fn: Any) -> Any:
    try:
        return fn()
    except svc.InviteError as e:
        raise HTTPException(status_code=e.status_code, detail=e.message) from e


def _people(db: Session) -> list[User]:
    return [u for u in UserRepository(db).list_all() if u.active]


def _names(db: Session) -> dict[str, str]:
    return {u.id: u.name for u in UserRepository(db).list_all()}


def _length(db: Session, meeting_id: str) -> int | None:
    latest = AgendaRepository(db).latest_version(meeting_id)
    if latest is None:
        return None
    return sum(int(i.get("minutes", 0)) for i in latest.items) or None


def _send(
    db: Session,
    persona: dict[str, Any],
    meeting: Meeting | None,
    kind: str,
    subject: str,
    body: str,
    needs_ack: bool,
    calendar: bytes | None = None,
    to: list[User] | None = None,
    guests: list[str] | None = None,
    guest_body: str | None = None,
    files: svc.Files = (),
) -> tuple[Message, dict[str, str], dict[str, str]]:
    people = to if to is not None else [u for u in _people(db) if u.id != persona["id"]]
    statuses = svc.deliver(people, subject, body, calendar, files)
    guest_statuses = svc.deliver_guests(
        guests or [], subject, guest_body or svc.guest_text(body), calendar, files
    )
    msg = MessageRepository(db).add(
        meeting.id if meeting else None,
        kind,
        subject,
        body,
        needs_ack,
        persona["id"],
        statuses,
        guest_statuses,
        list(files),
    )
    return msg, statuses, guest_statuses


def notify(
    db: Session, persona: dict[str, Any], meeting: Meeting, user_ids: list[str], subject: str, body: str
) -> None:
    """A notice to these people only (never the whole board): on their Messages page, and emailed
    when email is set up. Nobody is sent a notice about their own action."""
    to = [u for u in _people(db) if u.id in user_ids and u.id != persona["id"]]
    if to:
        _send(db, persona, meeting, "note", subject, body, False, to=to)


async def _parse(  # noqa: UP047 — the server runs Python 3.10
    request: Request, model: type[B]
) -> tuple[B, list[tuple[str | None, bytes]]]:
    """The body as JSON, or — with attached files — a multipart form: the same JSON in "payload"
    plus the files. Reads at most the attachment limit (and one byte more, to say it is too big)."""
    files: list[tuple[str | None, bytes]] = []
    try:
        if request.headers.get("content-type", "").startswith("multipart/form-data"):
            form = await request.form()
            payload = form.get("payload")
            body = model.model_validate_json(payload if isinstance(payload, str) else "{}")
            budget = svc.MAX_ATTACH_BYTES + 1
            for f in form.getlist("files"):
                if isinstance(f, StarletteUpload):
                    data = await f.read(budget)
                    budget = max(budget - len(data), 1)
                    files.append((f.filename, data))
        else:
            body = model.model_validate(await request.json())
    except ValidationError as e:
        raise HTTPException(status_code=422, detail=e.errors(include_url=False)) from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail="The request could not be read. Try again.") from e
    return body, files


def _invited(db: Session, meeting_id: str) -> tuple[set[str], set[str]]:
    """Members asked to answer (everyone the invitation went to, and whoever sent it) and the
    guest email addresses it went to."""
    members, guests, senders = MessageRepository(db).invited(meeting_id)
    return members | senders, guests


def send_change_notice(
    db: Session, persona: dict[str, Any], meeting: Meeting, before: dict[str, Any]
) -> None:
    """Called after the chair/secretary edits a meeting that already has an invitation out.
    Goes to the people who were invited (members and guests), not the whole board."""
    what = svc.changes(before, meeting)
    if not meeting.invited_at or not what:
        return
    MeetingRepository(db).bump_calendar(meeting)
    subject, body = svc.change_notice(meeting, what, persona["name"])
    members, guests = _invited(db, meeting.id)
    to = [u for u in _people(db) if u.id in members and u.id != persona["id"]] if members else None
    _send(
        db,
        persona,
        meeting,
        "change",
        subject,
        body,
        True,
        svc.calendar_file(meeting, _length(db, meeting.id)),
        to=to,
        guests=sorted(guests),
        guest_body=svc.change_notice(meeting, what, persona["name"], guest=True)[1],
    )
    write_audit(
        persona["id"],
        "message.change",
        meeting.id,
        f"{persona['name']} told the board about a change to the {meeting.title}",
    )


# --- save the date --------------------------------------------------------------------------------
@router.get("/scheduled-meetings/{meeting_id}/calendar.ics")
def calendar(
    meeting_id: str, demo_persona: str | None = Cookie(default=None), db: Session = Depends(get_db)
) -> Response:
    _signed_in(demo_persona)
    meeting = _meeting(db, meeting_id)
    return Response(
        svc.calendar_file(meeting, _length(db, meeting_id)),
        media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{meeting_id}.ics"'},
    )


@router.get("/scheduled-meetings/{meeting_id}/invitation")
def invitation(
    meeting_id: str, demo_persona: str | None = Cookie(default=None), db: Session = Depends(get_db)
) -> dict[str, Any]:
    persona = _signed_in(demo_persona)
    meeting = _meeting(db, meeting_id)
    repo = MessageRepository(db)
    mine = repo.rsvp(meeting_id, persona["id"])
    members, guests = _invited(db, meeting_id)
    out: dict[str, Any] = {
        "invited": persona["id"] in members,
        "when": svc.when_line(meeting),
        "dinner": svc.dinner_line(meeting),
        "has_dinner": bool(meeting.dinner_time or meeting.dinner_location),
        "invited_at": meeting.invited_at.isoformat() if meeting.invited_at else None,
        "upcoming": meeting.meeting_date >= today(),
        "google_link": svc.google_link(meeting, _length(db, meeting_id)),
        "mine": (
            {
                "attending": mine.attending,
                "dinner": mine.dinner,
                "mode": mine.attendance_mode,
                "updated_at": mine.updated_at.isoformat(),
            }
            if mine
            else None
        ),
        "can_send": persona["id"] in SENDERS,
    }
    if persona["id"] in SENDERS:
        answers = {r.user_id: r for r in repo.rsvps(meeting_id)}
        names = _names(db)
        stand_ins = {
            r.member_id: names.get(r.stand_in_id, r.stand_in_id)
            for r in StandInRepository(db).for_meeting(meeting_id)
        }
        out["answers"] = [
            {
                "user_id": u.id,
                "name": u.name,
                "role": u.role,
                "invited": u.id in members,
                "attending": answers[u.id].attending if u.id in answers else None,
                "dinner": answers[u.id].dinner if u.id in answers else None,
                "mode": answers[u.id].attendance_mode if u.id in answers else None,
                "updated_at": answers[u.id].updated_at.isoformat() if u.id in answers else None,
                "stand_in": stand_ins.get(u.id),
            }
            for u in _people(db)
        ]
        out["guests"] = sorted(guests)
    return out


def _recipients(
    db: Session, persona: dict[str, Any], body: SendInvitation | NewMessage, raw_files: list[Any]
) -> tuple[list[User], list[str], list[tuple[str, str, bytes]]]:
    emails = _run(lambda: svc.check_emails(body.external))
    members, guests = _run(
        lambda: svc.pick_people(_people(db), persona["id"], body.to, body.user_ids, emails)
    )
    return members, guests, _run(lambda: svc.check_files(raw_files))


def _who(members: list[User], guests: list[str], files: list[Any]) -> str:
    """For the audit sentence: "to 3 board members and 1 guest, with 2 files"."""
    parts = [f"{len(members)} board member{'s' * (len(members) != 1)}"] if members else []
    if guests:
        parts.append(f"{len(guests)} guest{'s' * (len(guests) != 1)} ({', '.join(guests)})")
    out = " to " + " and ".join(parts)
    if files:
        out += f", with {len(files)} file{'s' * (len(files) != 1)} attached"
    return out


async def _invite_body(request: Request) -> tuple[SendInvitation, list[tuple[str | None, bytes]]]:
    return await _parse(request, SendInvitation)


async def _message_body(request: Request) -> tuple[NewMessage, list[tuple[str | None, bytes]]]:
    return await _parse(request, NewMessage)


# Sending stays a plain (non-async) function: FastAPI runs it in a worker thread, so the
# one-by-one SMTP sends never hold up other people's requests.
@router.post("/scheduled-meetings/{meeting_id}/invite")
def send_invitation(
    meeting_id: str,
    parsed: tuple[SendInvitation, list[tuple[str | None, bytes]]] = Depends(_invite_body),
    demo_persona: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """JSON, or a multipart form ("payload" + "files") when files are attached. Sends to all
    board members, the selected ones, and/or guest email addresses (email only)."""
    persona = _sender(demo_persona)
    meeting = _meeting(db, meeting_id)
    body, raw_files = parsed
    if not body.confirmed:
        raise HTTPException(
            status_code=400, detail="Tick the box to confirm the invitation is ready to send."
        )
    if meeting.meeting_date < today():
        raise HTTPException(status_code=409, detail="This meeting has already taken place.")
    members, guests, files = _recipients(db, persona, body, raw_files)
    again = meeting.invited_at is not None
    MeetingRepository(db).mark_invited(meeting, _now())
    subject, text = svc.invitation(meeting, persona["name"], body.note)
    _, statuses, guest_statuses = _send(
        db,
        persona,
        meeting,
        "invitation",
        subject,
        text,
        False,
        svc.calendar_file(meeting, _length(db, meeting_id)),
        to=members,
        guests=guests,
        guest_body=svc.guest_invitation(meeting, persona["name"], body.note),
        files=files,
    )
    write_audit(
        persona["id"],
        "message.invite",
        meeting_id,
        f"{persona['name']} sent the invitation{' again' if again else ''} for the {meeting.title}"
        + _who(members, guests, files),
    )
    return {
        "sent_to": len(statuses) + len(guest_statuses),
        "summary": svc.email_summary(statuses, guest_statuses),
    }


@router.put("/scheduled-meetings/{meeting_id}/rsvp")
def answer(
    meeting_id: str,
    body: Rsvp,
    demo_persona: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    persona = _signed_in(demo_persona)
    meeting = _meeting(db, meeting_id)
    if meeting.meeting_date < today():
        raise HTTPException(status_code=409, detail="This meeting has already taken place.")
    attending = _run(lambda: svc.check_answer(body.attending, "meeting"))
    has_dinner = bool(meeting.dinner_time or meeting.dinner_location)
    dinner = _run(lambda: svc.check_answer(body.dinner, "dinner", required=False)) if has_dinner else None
    mode = _run(lambda: svc.check_mode(attending, body.mode))
    MessageRepository(db).save_rsvp(meeting_id, persona["id"], attending, dinner, _now(), mode)
    if attending == "yes":  # coming after all: nobody needs to stand in for them
        StandInRepository(db).remove(meeting_id, persona["id"])
    me = UserRepository(db).get(persona["id"])
    subject, text = svc.rsvp_confirmation(meeting, persona["name"], attending, dinner, mode)
    _send(db, persona, meeting, "rsvp", subject, text, False, to=[me] if me else [])
    sentence = f"{persona['name']} answered {attending} for the {meeting.title}"
    if mode:
        sentence += f" ({svc.MODE_WORDS[mode].lower()})"
    if dinner:
        sentence += f" and {dinner} for the dinner"
    write_audit(persona["id"], "rsvp.answer", meeting_id, sentence)
    return {"attending": attending, "dinner": dinner, "mode": mode}


# --- messages -------------------------------------------------------------------------------------
def _view(
    msg: Message,
    persona_id: str,
    names: dict[str, str],
    titles: dict[str, str],
    rcpts: list[Any],
    guests: list[Any] | None = None,
    files: list[tuple[int, str, int]] | None = None,
) -> dict[str, Any]:
    mine = next((r for r in rcpts if r.user_id == persona_id), None)
    out: dict[str, Any] = {
        "id": msg.id,
        "meeting_id": msg.meeting_id,
        "meeting_title": titles.get(msg.meeting_id or ""),
        "kind": msg.kind,
        "subject": msg.subject,
        "body": msg.body,
        "needs_ack": msg.needs_ack,
        "sender": names.get(msg.sender_id, msg.sender_id),
        "sent_by_me": msg.sender_id == persona_id,
        "created_at": msg.created_at.isoformat(),
        "attachments": [{"id": aid, "name": name, "size": size} for aid, name, size in files or []],
        "mine": (
            {
                "acknowledged_at": mine.acknowledged_at.isoformat() if mine.acknowledged_at else None,
                "email_status": mine.email_status,
            }
            if mine
            else None
        ),
    }
    if persona_id in SENDERS:
        out["recipients"] = [
            {
                "name": names.get(r.user_id, r.user_id),
                "email_status": r.email_status,
                "acknowledged_at": r.acknowledged_at.isoformat() if r.acknowledged_at else None,
            }
            for r in sorted(rcpts, key=lambda r: names.get(r.user_id, ""))
        ] + [
            {"name": g.email, "guest": True, "email_status": g.email_status, "acknowledged_at": None}
            for g in guests or []
        ]
    return out


def _views(db: Session, persona_id: str, msgs: list[Message]) -> list[dict[str, Any]]:
    repo = MessageRepository(db)
    ids = [m.id for m in msgs]
    rcpts, guests, files = repo.recipients(ids), repo.guests(ids), repo.attachment_list(ids)
    names = _names(db)
    titles = {m.id: m.title for m in MeetingRepository(db).list_all()}
    return [_view(m, persona_id, names, titles, rcpts[m.id], guests[m.id], files[m.id]) for m in msgs]


@router.get("/messages")
def list_messages(
    demo_persona: str | None = Cookie(default=None), db: Session = Depends(get_db)
) -> list[dict[str, Any]]:
    persona = _signed_in(demo_persona)
    repo = MessageRepository(db)
    # The chair and secretary see every message; RSVP confirmations stay private to the member.
    msgs = (
        [m for m in repo.list_all() if m.kind != "rsvp" or m.sender_id == persona["id"]]
        if persona["id"] in SENDERS
        else repo.list_for(persona["id"])
    )
    return _views(db, persona["id"], msgs)


@router.post("/messages", status_code=201)
def new_message(
    parsed: tuple[NewMessage, list[tuple[str | None, bytes]]] = Depends(_message_body),
    demo_persona: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """JSON, or a multipart form ("payload" + "files") when files are attached."""
    persona = _sender(demo_persona)
    body, raw_files = parsed
    if not body.confirmed:
        raise HTTPException(status_code=400, detail="Tick the box to confirm the message is ready to send.")
    meeting = _meeting(db, body.meeting_id) if body.meeting_id else None
    members, guests, files = _recipients(db, persona, body, raw_files)
    text = f"{body.body.strip()}\n\n{persona['name']}\n\nRead this in the board app: {svc.app_url()}"
    msg, statuses, guest_statuses = _send(
        db,
        persona,
        meeting,
        "note",
        body.subject.strip(),
        text,
        body.needs_ack,
        to=members,
        guests=guests,
        files=files,
    )
    write_audit(
        persona["id"],
        "message.send",
        str(msg.id),
        f'{persona["name"]} sent a message, "{msg.subject}",' + _who(members, guests, files),
    )
    return {"id": msg.id, "summary": svc.email_summary(statuses, guest_statuses)}


def _can_read(db: Session, persona_id: str, msg: Message | None) -> bool:
    return msg is not None and bool(
        persona_id in SENDERS
        or msg.sender_id == persona_id
        or MessageRepository(db).recipient(msg.id, persona_id)
    )


@router.get("/messages/{message_id}/attachments/{attachment_id}")
def attachment(
    message_id: int,
    attachment_id: int,
    demo_persona: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> Response:
    """A file sent with a message, for the people who can read the message (everyone else 404)."""
    persona = _signed_in(demo_persona)
    repo = MessageRepository(db)
    readable = _can_read(db, persona["id"], repo.get(message_id))
    row = repo.attachment(message_id, attachment_id) if readable else None
    if row is None:
        raise HTTPException(status_code=404, detail="Not found")
    disposition = "inline" if row.content_type == "application/pdf" else "attachment"
    ascii_name = row.filename.encode("ascii", "replace").decode().replace('"', "'")
    return Response(
        content=row.data,
        media_type=row.content_type,
        headers={
            "Content-Disposition": f'{disposition}; filename="{ascii_name}"; '
            f"filename*=UTF-8''{quote(row.filename)}",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )


@router.post("/messages/{message_id}/acknowledge")
def acknowledge(
    message_id: int, demo_persona: str | None = Cookie(default=None), db: Session = Depends(get_db)
) -> dict[str, Any]:
    persona = _signed_in(demo_persona)
    repo = MessageRepository(db)
    row = repo.recipient(message_id, persona["id"])
    msg = repo.get(message_id)
    if row is None or msg is None:
        raise HTTPException(status_code=404, detail="Not found")
    if row.acknowledged_at is None:
        repo.acknowledge(row, _now())
        write_audit(
            persona["id"], "message.ack", str(message_id), f'{persona["name"]} acknowledged "{msg.subject}"'
        )
    return {"acknowledged_at": row.acknowledged_at.isoformat() if row.acknowledged_at else None}


@router.post("/messages/{message_id}/email-me")
def email_me(
    message_id: int, demo_persona: str | None = Cookie(default=None), db: Session = Depends(get_db)
) -> dict[str, Any]:
    persona = _signed_in(demo_persona)
    repo = MessageRepository(db)
    msg = repo.get(message_id)
    if msg is None or not _can_read(db, persona["id"], msg):
        raise HTTPException(status_code=404, detail="Not found")
    me = UserRepository(db).get(persona["id"])
    if me is None or not me.email:
        raise HTTPException(
            status_code=400, detail="Your account has no email address. Ask the secretary to add it."
        )
    meeting = MeetingRepository(db).get(msg.meeting_id) if msg.meeting_id else None
    ics = (
        svc.calendar_file(meeting, _length(db, meeting.id))
        if meeting and msg.kind in ("invitation", "change")
        else None
    )
    files = [(a.filename, a.content_type, a.data) for a in repo.attachments(message_id)]
    try:
        mailer.send(me.email, msg.subject, msg.body, ics, files)
    except mailer.MailError as e:
        raise HTTPException(status_code=503, detail=f"{e} The message is still here in the app.") from e
    write_audit(
        persona["id"],
        "message.copy",
        str(message_id),
        f'{persona["name"]} emailed themself a copy of "{msg.subject}"',
    )
    return {"sent_to": me.email}


@router.get("/governance/protocol")
def protocol(demo_persona: str | None = Cookie(default=None)) -> dict[str, Any]:
    """The board protocol and ERISA oversight guide, for reading at any time."""
    _signed_in(demo_persona)
    title, sections = governance.load()
    return {"title": title, "sections": [{"id": s.id, "title": s.title, "text": s.text} for s in sections]}


@router.get("/governance/esop-material")
def esop_material(demo_persona: str | None = Cookie(default=None)) -> dict[str, Any]:
    """The ESOP Association's fiduciary rules, copied in with its source link; when there is no
    copy, a message and still the link."""
    _signed_in(demo_persona)
    return esop_material_svc.material()


@router.get("/me/pending")
def pending(demo_persona: str | None = Cookie(default=None), db: Session = Depends(get_db)) -> dict[str, Any]:
    """What the sign-in pop-up asks: invitations not yet answered, changes not yet acknowledged
    (and, for the bell only, "notices": what was sent to this person or waits on them).
    Everyone the invitation went to is asked, and whoever sent it (they are counted in "Who is
    coming"). Members left out of a selected invitation are not asked. The pop-up loads at
    sign-in, so it never interrupts the person who has just sent the invitation."""
    persona = _signed_in(demo_persona)
    repo = MessageRepository(db)
    invites = [
        {
            "meeting_id": m.id,
            "title": m.title,
            "when": svc.when_line(m),
            "dinner": svc.dinner_line(m),
        }
        for m in MeetingRepository(db).list_all()
        if m.invited_at
        and m.meeting_date >= today()
        and repo.rsvp(m.id, persona["id"]) is None
        and persona["id"] in _invited(db, m.id)[0]
    ]
    # A published agenda not yet answered ("Is this agenda okay?"), for the invited members.
    agendas = []
    for m in MeetingRepository(db).list_all():
        if not m.invited_at or m.meeting_date < today():
            continue
        latest = AgendaRepository(db).latest_version(m.id)
        if latest is None or persona["id"] not in agenda_votes.asked(_invited(db, m.id)[0], True):
            continue
        if AgendaVoteRepository(db).get(m.id, latest.version, persona["id"]) is None:
            agendas.append(
                {
                    "meeting_id": m.id,
                    "title": m.title,
                    "when": svc.when_line(m),
                    "version": latest.version,
                    "items": [
                        {
                            "title": i.get("title", ""),
                            "time": i["start_time"],
                            "presenter": i.get("presenter", ""),
                        }
                        for i in agenda_svc.with_times(latest.items, m.start_time)
                    ],
                }
            )
    from app.services import attention  # local: avoid an import cycle

    return {
        "invitations": invites,
        "agendas": agendas,
        "acknowledge": _views(db, persona["id"], repo.unacknowledged(persona["id"])),
        # Everything else sent to this person or waiting on them (reports received, minutes to
        # approve, ...): the same list as on Home, shown under the bell.
        "notices": attention.collect(db, persona["id"]) + _note_notices(db, persona["id"]),
    }


NOTE_DAYS = 14  # notices older than this are only on the Messages page


def _note_notices(db: Session, persona_id: str) -> list[dict[str, Any]]:
    """Notices sent to this person in the last two weeks and not opened from the bell yet. Opening
    one from the bell marks it (POST /messages/{id}/acknowledge), and it leaves the bell."""
    names = _names(db)
    since = _now() - timedelta(days=NOTE_DAYS)

    def text(m: Message) -> str:  # "Bob Grote says …", not "Bob Grote: Bob Grote says …"
        who = names.get(m.sender_id, m.sender_id)
        return m.subject if m.subject.startswith(who) else f"{who}: {m.subject}"

    return [
        {
            "text": text(m),
            "link": "/messages",
            "late": False,
            "message_id": m.id,
        }
        for m in MessageRepository(db).unread_notes(persona_id, since)
    ]
