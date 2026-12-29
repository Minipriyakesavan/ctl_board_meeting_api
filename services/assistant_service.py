"""Ask the assistant: grounded Q&A over real board documents. Retrieve (Postgres full-text
search) then generate (Gemma via app/ai/llm_client.py) — the model only ever sees the retrieved
pages, never the whole corpus, and is told to say so plainly when the context has no answer.
"""

from __future__ import annotations

import re
from collections.abc import Callable

from sqlalchemy.orm import Session

from app.ai.llm_client import LLMClient
from app.audit import write_audit
from app.repositories.document_repository import ChunkHit, DocumentRepository
from app.services import governance
from app.services.minutes_approval import board_cycle_enabled

SYSTEM_PROMPT = (
    "You are the CTL Board assistant. Answer only using the numbered context documents given "
    "below — never from outside knowledge. If the context does not answer the question, say so "
    "plainly instead of guessing. Each context document starts with its file name and meeting; "
    "if the user is looking for a file (even by part of its name), say which meeting it is from "
    "and summarise what it covers. The board includes older, non-technical members: use short, "
    "direct sentences written as plain paragraphs — no bullet points, no asterisks, no dashes. "
    "You may use **bold** for file names. Cite the context you used inline like [1], [2]. "
    'Context named "Board meeting calendar" is the app\'s current list of meetings and published '
    "agendas: use it for questions about the next or upcoming meetings. "
    'Context named "Board protocol and ERISA oversight" is the board\'s own governance guide: on '
    "questions about board procedure, ERISA, fiduciary duties or the ESOP Trustee, follow it and "
    "cite it. "
    "Never use LaTeX — write a plain arrow (→) instead of $\\rightarrow$, and never wrap "
    "things in single $ signs."
)

_CITATION_RE = re.compile(r"\[(\d+)\]")
_MAX_CONTEXT_CHARS = 6000  # keeps prompt + context well under a small model's context window


def _build_context(
    hits: list[ChunkHit], budget: int = _MAX_CONTEXT_CHARS, label: Callable[[ChunkHit], str] | None = None
) -> tuple[str, int]:
    """Returns (context, hits_included) — stops adding hits once the char budget is spent, so
    citations only ever point at chunks the model actually saw. label: extra words after the
    meeting (the chat adds the meeting's date).
    """
    parts: list[str] = []
    total = 0
    included = 0
    for i, hit in enumerate(hits, start=1):
        page = f", page {hit.page_number}" if hit.page_number else ""
        extra = label(hit) if label else ""
        part = f"[{i}] {hit.filename} ({hit.meeting}{extra}{page}):\n{hit.content}"
        if total + len(part) > budget and parts:
            break
        parts.append(part)
        total += len(part)
        included = i
    return "\n\n".join(parts), included


def _citations_used(answer: str, hits: list[ChunkHit]) -> list[dict[str, object]]:
    indices = sorted(set(int(m) for m in _CITATION_RE.findall(answer)))
    out = []
    for idx in indices:
        if 1 <= idx <= len(hits):
            hit = hits[idx - 1]
            out.append(
                {
                    "citation_index": idx,
                    "document_id": hit.document_id,
                    "filename": hit.filename,
                    "meeting": hit.meeting,
                    "page_number": hit.page_number,
                }
            )
    return out


def _protocol_hits(question: str) -> list[ChunkHit]:
    """Matching sections of the board protocol / ERISA guide, as context entries. document_id 0
    tells the app to open the Board protocol page instead of a document."""
    if not board_cycle_enabled():
        return []
    return [
        ChunkHit(
            document_id=0,
            filename=governance.SOURCE_NAME,
            relative_path="",
            meeting=s.title,
            page_number=None,
            content=governance.plain(s.text),
            rank=1.0,
        )
        for s in governance.search(question)
    ]


CALENDAR_NAME = "Board meeting calendar"
# Only questions about meetings still to come: "agenda" alone also fits "the agenda for August
# 2026", which the old papers answer, so it needs a word like "next" or "upcoming" with it.
_FUTURE = re.compile(r"\b(next|upcoming|coming up|forthcoming|future|scheduled)\b", re.I)
_MEETING = re.compile(r"\b(meeting|meetings|agenda|date|dinner|when)\b", re.I)


def _about_coming_meetings(question: str) -> bool:
    return bool(_FUTURE.search(question) and _MEETING.search(question))


def _calendar_hit(db: Session, question: str) -> list[ChunkHit]:
    """The app's own meetings, for "When is the next meeting / what is on its agenda?". Only
    published agendas: a draft is the chair's until it is published. document_id -1 tells the
    app to open the Meetings page."""
    if not board_cycle_enabled() or not _about_coming_meetings(question):
        return []
    from app.clock import today
    from app.repositories.agenda_repository import AgendaRepository
    from app.repositories.meeting_repository import MeetingRepository
    from app.services.invitations import dinner_line, when_line

    agendas = AgendaRepository(db)
    lines = [f"Today is {today():%A, %B} {today().day}, {today().year}."]
    upcoming = [m for m in MeetingRepository(db).list_all() if m.meeting_date >= today()]
    if not upcoming:
        lines.append("No upcoming board meeting has been scheduled in the app yet.")
    for i, m in enumerate(upcoming[:4]):
        label = "The next board meeting" if i == 0 else "A later board meeting"
        lines.append(f"{label} is the {m.title}: {when_line(m)}.")
        if d := dinner_line(m):
            lines.append(d + ".")
        latest = agendas.latest_version(m.id)
        if latest and latest.items:
            lines.append(f"Its published agenda (version {latest.version}):")
            for n, it in enumerate(latest.items, 1):
                lines.append(f"{n}. {it.get('title')} - {it.get('presenter')}, {it.get('minutes')} minutes")
        else:
            lines.append("Its agenda has not been published yet.")
    return [
        ChunkHit(
            document_id=-1,
            filename=CALENDAR_NAME,
            relative_path="",
            meeting="Meetings in the app",
            page_number=None,
            content="\n".join(lines),
            rank=1.0,
        )
    ]


def ask(db: Session, llm: LLMClient, question: str, actor: str) -> dict[str, object]:
    repo = DocumentRepository(db)
    # The app's own calendar and the protocol go first: they answer "when is the next meeting"
    # and governance questions better than old papers do.
    hits = _calendar_hit(db, question) + _protocol_hits(question) + repo.search(question, limit=8)

    if not hits:
        answer = "I could not find anything about this in the board documents."
        citations: list[dict[str, object]] = []
    else:
        context, included = _build_context(hits)
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"Context:\n{context}\n\nQuestion: {question}"},
        ]
        answer = llm.complete(messages)  # LLMError propagates — the router turns it into a 503
        citations = _citations_used(answer, hits[:included])

    # Never log the question/answer text (CLAUDE.md) — just that the assistant was used.
    write_audit(
        actor=actor,
        action="assistant.ask",
        target="assistant",
        sentence=f"{actor} asked the assistant a question",
    )
    return {"answer": answer, "citations": citations}
