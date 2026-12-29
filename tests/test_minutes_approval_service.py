"""CR-01 chair approval: pure rules (no database)."""

import pytest

from app.services import minutes_approval as svc


def test_happy_path_with_a_return() -> None:
    assert svc.transition("draft", "send") == ("with_chair", None)
    assert svc.transition("with_chair", "return", "  Fix item 3 ") == ("draft", "Fix item 3")
    assert svc.transition("draft", "send") == ("with_chair", None)
    assert svc.transition("with_chair", "approve") == ("approved", None)


@pytest.mark.parametrize(
    ("status", "action", "reason", "code"),
    [
        ("with_chair", "send", None, 409),
        ("approved", "send", None, 409),
        ("draft", "approve", None, 409),
        ("approved", "approve", None, 409),
        ("draft", "return", "Fix", 409),
        ("with_chair", "return", "   ", 400),
        ("with_chair", "return", "x" * 501, 400),
    ],
)
def test_refused_changes(status, action, reason, code) -> None:
    with pytest.raises(svc.MinutesError) as e:
        svc.transition(status, action, reason)
    assert e.value.status_code == code


@pytest.mark.parametrize(
    ("persona", "action", "code"),
    [
        ("sec", "send", None),
        ("chair", "send", 403),
        ("ellis", "send", 404),
        ("chair", "approve", None),
        ("sec", "approve", 403),
        ("cio", "approve", 404),
        ("chair", "return", None),
        ("sec", "return", 403),
    ],
)
def test_who_may_act(persona, action, code) -> None:
    if code is None:
        svc.check_allowed(persona, action)
        return
    with pytest.raises(svc.MinutesError) as e:
        svc.check_allowed(persona, action)
    assert e.value.status_code == code


def test_view_flags() -> None:
    assert svc.view("draft", None, "sec")["can_send"] is True
    assert svc.view("draft", None, "chair")["can_send"] is False
    assert svc.view("with_chair", None, "chair")["can_approve"] is True
    assert svc.view("with_chair", None, "sec")["can_approve"] is False
    assert "can_reset" not in svc.view("approved", None, "chair")


def test_audit_sentences() -> None:
    assert svc.sentence("C.K. Satyapriya", "approve", None, "February 2027 Board Meeting") == (
        "C.K. Satyapriya approved the February 2027 Board Meeting minutes"
    )


def test_the_chair_approves_a_draft_directly_only_when_someone_else_took_the_notes() -> None:
    assert svc.transition("draft", "approve", direct=True) == ("approved", None)
    with pytest.raises(svc.MinutesError):
        svc.transition("draft", "approve")
    assert svc.view("draft", None, "chair", direct=True)["can_approve"] is True
    assert svc.view("draft", None, "chair")["can_approve"] is False
    assert svc.view("draft", None, "ellis", direct=True)["can_approve"] is False
