"""HTTP only: parse, call service, return (CLAUDE.md). Real "Ask the assistant" — grounded Q&A
over actual CTL board documents (app/services/assistant_service.py), not demo.py's canned
answers over the fictional 2026 demo data.

Auth reuses demo.py's cookie-based persona check — the real session system (Argon2id + TOTP)
is a separate ticket (W1); this isn't a second auth system, just the one that exists today.
"""

from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Cookie, Depends, HTTPException, Response, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.ai.llm_client import LLMError, get_llm_client
from app.audit import write_audit
from app.database import get_db
from app.repositories.assistant_chat_repository import AssistantChatRepository
from app.routers.demo import _persona
from app.services import assistant_chat as chat_svc
from app.services import assistant_service, renditions, report_export
from app.services.minutes_approval import board_cycle_enabled

router = APIRouter(prefix="/assistant")


@router.post("/ask")
def ask(
    question: str,
    demo_persona: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    persona = _persona(demo_persona)
    try:
        return assistant_service.ask(db, get_llm_client(), question, actor=persona["name"])
    except LLMError as e:
        raise HTTPException(
            status_code=503, detail="The assistant can't answer right now. Try again in a few minutes."
        ) from e


# --- CR-01: chat with memory and attached files (behind FEATURE_BOARD_CYCLE) ---------------------
# New endpoints next to /ask rather than widening it (CLAUDE.md). Each one is for the signed-in
# person only: the repository scopes every query to their id.


def _signed_in(demo_persona: str | None) -> dict[str, Any]:
    persona = _persona(demo_persona)
    if not board_cycle_enabled():
        raise HTTPException(status_code=404, detail="Not found")
    return persona


def _fail(e: chat_svc.ChatError) -> HTTPException:
    return HTTPException(status_code=e.status_code, detail=e.message)


class ChatTurn(BaseModel):
    role: str
    text: str


class ChatBody(BaseModel):
    question: str
    history: list[ChatTurn] = []
    file_ids: list[int] = []


class MemoryBody(BaseModel):
    text: str


class AnswerFileBody(BaseModel):
    title: str = "Answer from the assistant"
    text: str
    format: str = "pdf"


@router.post("/chat")
def chat(
    body: ChatBody, demo_persona: str | None = Cookie(default=None), db: Session = Depends(get_db)
) -> dict[str, Any]:
    persona = _signed_in(demo_persona)
    try:
        return chat_svc.chat(
            db,
            get_llm_client(),
            persona["id"],
            persona["name"],
            body.question,
            [t.model_dump() for t in body.history],
            body.file_ids,
        )
    except chat_svc.ChatError as e:
        raise _fail(e) from e
    except LLMError as e:
        raise HTTPException(
            status_code=503, detail="The assistant can't answer right now. Try again in a few minutes."
        ) from e


@router.get("/files")
def list_files(
    demo_persona: str | None = Cookie(default=None), db: Session = Depends(get_db)
) -> list[dict[str, Any]]:
    persona = _signed_in(demo_persona)
    chat_svc.tidy(db, persona["id"])  # files from a session that ran out (no sign-out) go too
    return [chat_svc.file_view(f) for f in AssistantChatRepository(db).files(persona["id"])]


@router.post("/files")
async def upload_files(
    files: list[UploadFile], demo_persona: str | None = Cookie(default=None), db: Session = Depends(get_db)
) -> list[dict[str, Any]]:
    persona = _signed_in(demo_persona)
    if len(files) > chat_svc.MAX_FILES:
        raise HTTPException(status_code=400, detail=f"Attach up to {chat_svc.MAX_FILES} files at a time.")
    chat_svc.tidy(db, persona["id"])
    read: list[tuple[str, int, str]] = []
    for f in files:  # read all first: one bad file stops the upload before anything is saved
        data = await f.read(chat_svc.MAX_FILE_BYTES + 1)
        try:
            name, text = chat_svc.read_file(f.filename, data)
        except chat_svc.ChatError as e:
            raise _fail(e) from e
        read.append((name, len(data), text))
    repo = AssistantChatRepository(db)
    saved = [repo.add_file(persona["id"], name, size, text) for name, size, text in read]
    write_audit(
        persona["id"],
        "assistant.file_upload",
        "assistant",
        f"{persona['name']} attached {len(saved)} file(s) to a question for the assistant",
    )
    return [chat_svc.file_view(f) for f in saved]


@router.post("/files/{file_id}/delete")
def delete_file(
    file_id: int, demo_persona: str | None = Cookie(default=None), db: Session = Depends(get_db)
) -> dict[str, Any]:
    persona = _signed_in(demo_persona)
    if not AssistantChatRepository(db).delete_file(persona["id"], file_id):
        raise HTTPException(status_code=404, detail="This file is no longer here.")
    write_audit(
        persona["id"],
        "assistant.file_delete",
        "assistant",
        f"{persona['name']} removed a file from the assistant chat",
    )
    return {"deleted": file_id}


@router.post("/files/clear")
def clear_files(
    demo_persona: str | None = Cookie(default=None), db: Session = Depends(get_db)
) -> dict[str, Any]:
    persona = _signed_in(demo_persona)
    n = AssistantChatRepository(db).clear_files(persona["id"])
    if n:
        write_audit(
            persona["id"],
            "assistant.file_delete",
            "assistant",
            f"{persona['name']} cleared the assistant chat files",
        )
    return {"deleted": n}


@router.get("/memories")
def list_memories(
    demo_persona: str | None = Cookie(default=None), db: Session = Depends(get_db)
) -> list[dict[str, Any]]:
    persona = _signed_in(demo_persona)
    return [chat_svc.memory_view(m) for m in AssistantChatRepository(db).memories(persona["id"])]


@router.post("/memories")
def add_memory(
    body: MemoryBody, demo_persona: str | None = Cookie(default=None), db: Session = Depends(get_db)
) -> dict[str, Any]:
    persona = _signed_in(demo_persona)
    try:
        text = chat_svc.check_memory(db, persona["id"], body.text)
    except chat_svc.ChatError as e:
        raise _fail(e) from e
    row = AssistantChatRepository(db).add_memory(persona["id"], text)
    write_audit(
        persona["id"],
        "assistant.memory_add",
        "assistant",
        f"{persona['name']} asked the assistant to remember a note",
    )
    return chat_svc.memory_view(row)


@router.post("/memories/{memory_id}/delete")
def delete_memory(
    memory_id: int, demo_persona: str | None = Cookie(default=None), db: Session = Depends(get_db)
) -> dict[str, Any]:
    persona = _signed_in(demo_persona)
    if not AssistantChatRepository(db).delete_memory(persona["id"], memory_id):
        raise HTTPException(status_code=404, detail="This note is no longer here.")
    write_audit(
        persona["id"],
        "assistant.memory_delete",
        "assistant",
        f"{persona['name']} deleted a note from the assistant's memory",
    )
    return {"deleted": memory_id}


@router.post("/memories/clear")
def clear_memories(
    demo_persona: str | None = Cookie(default=None), db: Session = Depends(get_db)
) -> dict[str, Any]:
    persona = _signed_in(demo_persona)
    n = AssistantChatRepository(db).clear_memories(persona["id"])
    if n:
        write_audit(
            persona["id"],
            "assistant.memory_delete",
            "assistant",
            f"{persona['name']} cleared the assistant's memory",
        )
    return {"deleted": n}


@router.post("/answer-file")
def answer_file(body: AnswerFileBody, demo_persona: str | None = Cookie(default=None)) -> Response:
    """An answer the person already read in the chat, as a PDF, Word or Excel file they download."""
    _signed_in(demo_persona)
    if body.format not in ("pdf", "docx", "xlsx"):
        raise HTTPException(status_code=400, detail="Choose PDF, Word or Excel.")
    if not body.text.strip():
        raise HTTPException(status_code=400, detail="There is no answer to save.")
    if body.format == "xlsx":
        sheet = report_export.xlsx_bytes(body.title[:200] or "Answer", body.text[:200_000])
        return Response(
            content=sheet,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={
                "Content-Disposition": "attachment; filename*=UTF-8''"
                + quote(report_export.file_name(body.title or "Answer from the assistant", "xlsx"))
            },
        )
    word = report_export.docx_bytes(body.title[:200] or "Answer from the assistant", body.text[:200_000])
    media = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    data = word
    if body.format == "pdf":
        try:
            data, media = report_export.pdf_bytes(word), "application/pdf"
        except renditions.RenditionError as e:
            raise HTTPException(
                status_code=503, detail="The PDF could not be made just now. Download the Word file instead."
            ) from e
    name = report_export.file_name(body.title or "Answer from the assistant", body.format)
    return Response(
        content=data,
        media_type=media,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"},
    )
