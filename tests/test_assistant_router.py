"""Permission check for /assistant/ask (CLAUDE.md: every endpoint needs a test for the role
that's denied). Nobody without a session may ask — doesn't touch the DB or the LLM.
"""

from fastapi.testclient import TestClient

from app.main import app


def test_ask_without_a_session_is_denied() -> None:
    response = TestClient(app).post("/assistant/ask", params={"question": "What is the budget?"})
    assert response.status_code == 401
