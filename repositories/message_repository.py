"""All database access for board messages, their recipients and meeting RSVPs."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models.message import (
    MeetingRsvp,
    Message,
    MessageAttachment,
    MessageGuest,
    MessageRecipient,
)


class MessageRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def add(
        self,
        meeting_id: str | None,
        kind: str,
        subject: str,
        body: str,
        needs_ack: bool,
        sender_id: str,
        recipients: dict[str, str],  # user id -> email status
        guests: dict[str, str] | None = None,  # email -> email status
        files: list[tuple[str, str, bytes]] | None = None,  # (name, content type, data)
    ) -> Message:
        msg = Message(
            meeting_id=meeting_id,
            kind=kind,
            subject=subject,
            body=body,
            needs_ack=needs_ack,
            sender_id=sender_id,
        )
        self.db.add(msg)
        self.db.flush()
        for user_id, status in recipients.items():
            self.db.add(MessageRecipient(message_id=msg.id, user_id=user_id, email_status=status))
        for email, status in (guests or {}).items():
            self.db.add(MessageGuest(message_id=msg.id, email=email, email_status=status))
        for name, ctype, data in files or []:
            self.db.add(
                MessageAttachment(
                    message_id=msg.id, filename=name, content_type=ctype, size=len(data), data=data
                )
            )
        self.db.commit()
        self.db.refresh(msg)
        return msg

    def guests(self, message_ids: list[int]) -> dict[int, list[MessageGuest]]:
        out: dict[int, list[MessageGuest]] = {i: [] for i in message_ids}
        if message_ids:
            q = select(MessageGuest).where(MessageGuest.message_id.in_(message_ids))
            for g in self.db.execute(q.order_by(MessageGuest.email)).scalars():
                out[g.message_id].append(g)
        return out

    def attachment_list(self, message_ids: list[int]) -> dict[int, list[tuple[int, str, int]]]:
        """(id, filename, size) per message, without loading the file data."""
        out: dict[int, list[tuple[int, str, int]]] = {i: [] for i in message_ids}
        if message_ids:
            q = (
                select(
                    MessageAttachment.message_id,
                    MessageAttachment.id,
                    MessageAttachment.filename,
                    MessageAttachment.size,
                )
                .where(MessageAttachment.message_id.in_(message_ids))
                .order_by(MessageAttachment.id)
            )
            for mid, aid, name, size in self.db.execute(q):
                out[mid].append((aid, name, size))
        return out

    def attachments(self, message_id: int) -> list[MessageAttachment]:
        q = select(MessageAttachment).where(MessageAttachment.message_id == message_id)
        return list(self.db.execute(q.order_by(MessageAttachment.id)).scalars())

    def attachment(self, message_id: int, attachment_id: int) -> MessageAttachment | None:
        row = self.db.get(MessageAttachment, attachment_id)
        return row if row is not None and row.message_id == message_id else None

    def invited(self, meeting_id: str) -> tuple[set[str], set[str], set[str]]:
        """Who has been sent an invitation for this meeting: (member ids, guest emails, senders)."""
        msgs = select(Message.id).where(Message.meeting_id == meeting_id, Message.kind == "invitation")
        members = set(
            self.db.execute(
                select(MessageRecipient.user_id).where(MessageRecipient.message_id.in_(msgs))
            ).scalars()
        )
        guests = set(
            self.db.execute(select(MessageGuest.email).where(MessageGuest.message_id.in_(msgs))).scalars()
        )
        senders = set(
            self.db.execute(
                select(Message.sender_id).where(
                    Message.meeting_id == meeting_id, Message.kind == "invitation"
                )
            ).scalars()
        )
        return members, guests, senders

    def get(self, message_id: int) -> Message | None:
        return self.db.get(Message, message_id)

    def list_all(self) -> list[Message]:
        return list(
            self.db.execute(select(Message).order_by(Message.created_at.desc(), Message.id.desc())).scalars()
        )

    def list_for(self, user_id: str) -> list[Message]:
        """Messages sent to this person or by them, newest first."""
        to_me = select(MessageRecipient.message_id).where(MessageRecipient.user_id == user_id)
        q = (
            select(Message)
            .where((Message.id.in_(to_me)) | (Message.sender_id == user_id))
            .order_by(Message.created_at.desc(), Message.id.desc())
        )
        return list(self.db.execute(q).scalars())

    def recipients(self, message_ids: list[int]) -> dict[int, list[MessageRecipient]]:
        out: dict[int, list[MessageRecipient]] = {i: [] for i in message_ids}
        if message_ids:
            q = select(MessageRecipient).where(MessageRecipient.message_id.in_(message_ids))
            for r in self.db.execute(q).scalars():
                out[r.message_id].append(r)
        return out

    def recipient(self, message_id: int, user_id: str) -> MessageRecipient | None:
        return self.db.get(MessageRecipient, (message_id, user_id))

    def acknowledge(self, row: MessageRecipient, now: datetime) -> None:
        row.acknowledged_at = now
        self.db.commit()

    def close_notes(self, meeting_id: str, subject_end: str, now: datetime) -> None:
        """Notices for a meeting whose subject ends so (e.g. "agenda needs a change") leave every
        bell: what they asked for is done."""
        notes = select(Message.id).where(
            Message.meeting_id == meeting_id,
            Message.kind == "note",
            Message.subject.endswith(subject_end),
        )
        self.db.execute(
            update(MessageRecipient)
            .where(MessageRecipient.message_id.in_(notes), MessageRecipient.acknowledged_at.is_(None))
            .values(acknowledged_at=now)
        )
        self.db.commit()

    def unacknowledged(self, user_id: str) -> list[Message]:
        q = (
            select(Message)
            .join(MessageRecipient, MessageRecipient.message_id == Message.id)
            .where(
                MessageRecipient.user_id == user_id,
                Message.needs_ack.is_(True),
                MessageRecipient.acknowledged_at.is_(None),
            )
            .order_by(Message.created_at)
        )
        return list(self.db.execute(q).scalars())

    def unread_notes(self, user_id: str, since: datetime) -> list[Message]:
        """Notices sent to this person (stand-in notes, "the agenda needs a change", ...) that
        need no acknowledgement and are not yet opened from the bell, newest first."""
        q = (
            select(Message)
            .join(MessageRecipient, MessageRecipient.message_id == Message.id)
            .where(
                MessageRecipient.user_id == user_id,
                Message.kind == "note",
                Message.needs_ack.is_(False),
                MessageRecipient.acknowledged_at.is_(None),
                Message.created_at >= since,
            )
            .order_by(Message.created_at.desc())
        )
        return list(self.db.execute(q).scalars())

    # --- RSVPs ---------------------------------------------------------------------------
    def rsvp(self, meeting_id: str, user_id: str) -> MeetingRsvp | None:
        return self.db.get(MeetingRsvp, (meeting_id, user_id))

    def rsvps(self, meeting_id: str) -> list[MeetingRsvp]:
        return list(
            self.db.execute(select(MeetingRsvp).where(MeetingRsvp.meeting_id == meeting_id)).scalars()
        )

    def save_rsvp(
        self,
        meeting_id: str,
        user_id: str,
        attending: str,
        dinner: str | None,
        now: datetime,
        mode: str | None = None,
    ) -> None:
        row = self.rsvp(meeting_id, user_id)
        if row is None:
            row = MeetingRsvp(meeting_id=meeting_id, user_id=user_id)
            self.db.add(row)
        row.attending, row.dinner, row.updated_at = attending, dinner, now
        row.attendance_mode = mode
        self.db.commit()
