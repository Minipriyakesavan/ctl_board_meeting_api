"""Board protocol / ERISA guide: readable by everyone signed in, and the assistant uses it.
Needs real Postgres at head (the assistant test searches the document index too).
"""

import os

import pytest
from fastapi.testclient import TestClient

from app.database import get_sessionmaker
from app.main import app
from app.services import assistant_service, governance

client = TestClient(app)


@pytest.fixture(autouse=True)
def flag_on(monkeypatch):
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "true")


def test_every_section_is_there() -> None:
    title, sections = governance.load()
    assert title == "Board protocol and ERISA fiduciary oversight"
    assert len(sections) == 15
    assert sections[-1].title == "Trustee 4. Red flags that require board action"
    assert "slow to respond to participant distribution questions" in sections[-1].text


@pytest.mark.parametrize(
    ("question", "section"),
    [
        (
            "Does the board approve the ESOP stock price?",
            "erisa-3-oversight-of-the-annual-valuation-and-financial-projections",
        ),
        ("What is our duty to monitor the trustee?", "erisa-2-the-duty-to-monitor-the-esop-trustee"),
        ("What is the quorum with 8 directors?", "2-standard-meeting-flow-and-order-of-business"),
    ],
)
def test_governance_questions_find_the_protocol(question: str, section: str) -> None:
    assert section in [s.id for s in governance.search(question)]  # both matches go to the assistant


@pytest.mark.parametrize(
    "question",
    [
        "When is the New Albany building finished?",
        "What was the 2026 budget?",
        "What did the board approve on February 11, 2025?",
        "What were the minutes of the August meeting?",
        "executive session with John Troyer",
        "what notice was given for the May meeting",
        "What was the stock valuation from GBQ?",
        "Who are the directors?",
    ],
)
def test_questions_about_the_documents_leave_the_protocol_out(question: str) -> None:
    assert governance.search(question) == []


def test_protocol_page_for_everyone_signed_in() -> None:
    client.cookies.set("demo_persona", "ellis")
    r = client.get("/governance/protocol")
    assert r.status_code == 200 and len(r.json()["sections"]) == 15
    client.cookies.clear()
    assert client.get("/governance/protocol").status_code == 401
    client.cookies.set("demo_persona", "ellis")
    os.environ["FEATURE_BOARD_CYCLE"] = "false"
    try:
        assert client.get("/governance/protocol").status_code == 404
    finally:
        os.environ["FEATURE_BOARD_CYCLE"] = "true"


class FakeLLM:
    def __init__(self) -> None:
        self.messages: list[dict[str, str]] = []

    def complete(self, messages: list[dict[str, str]]) -> str:
        self.messages = messages
        return "The board does not vote to approve the stock price [1]."


def test_assistant_answers_from_the_protocol_and_cites_it() -> None:
    llm = FakeLLM()
    db = get_sessionmaker()()
    try:
        out = assistant_service.ask(
            db, llm, "Does the board approve the ESOP stock price?", actor="Bob Grote"
        )
    finally:
        db.close()
    assert 'No board "approval" of stock price' in llm.messages[1]["content"]
    assert out["citations"][0]["document_id"] == 0
    assert out["citations"][0]["filename"] == governance.SOURCE_NAME


def test_assistant_ignores_the_protocol_with_the_flag_off(monkeypatch) -> None:
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "false")
    assert assistant_service._protocol_hits("Does the board approve the ESOP stock price?") == []
