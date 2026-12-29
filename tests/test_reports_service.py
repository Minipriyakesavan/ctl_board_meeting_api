"""Executive reports rules (spec 10, CR-01): pure, no database."""

from datetime import date
from types import SimpleNamespace

import pytest

from app.services import reports as svc


def test_roles_are_kept_in_one_place() -> None:
    # The CEO writes a report like the other executives; only the COO reviews (17 Dec 2026).
    assert svc.EXECUTIVES == ("ceo", "cfo", "cio", "cgo")
    assert svc.CONSOLIDATORS == ("coo",)
    svc.require("ceo", svc.EXECUTIVES)
    with pytest.raises(svc.ReportError) as e:
        svc.require("ceo", svc.CONSOLIDATORS)
    assert e.value.status_code == 404


def test_due_date_follows_the_lead_time() -> None:
    meeting = SimpleNamespace(meeting_date=date(2026, 1, 29), agenda_lead_days=14)
    assert svc.due_date(meeting) == date(2026, 1, 8)  # type: ignore[arg-type]
    meeting.agenda_lead_days = 21
    assert svc.due_date(meeting) == date(2026, 1, 1)  # type: ignore[arg-type]


def test_state_rules() -> None:
    assert svc.submit("requested") == "submitted"
    assert svc.submit("returned") == "submitted"
    assert svc.submit("submitted") == "submitted"  # replace files until accepted
    with pytest.raises(svc.ReportError):
        svc.submit("accepted")
    assert svc.accept("submitted") == "accepted"
    for bad in ("requested", "returned", "accepted"):
        with pytest.raises(svc.ReportError):
            svc.accept(bad)
    assert svc.return_report("submitted") == "returned"
    assert svc.return_report("accepted") == "returned"
    with pytest.raises(svc.ReportError):
        svc.return_report("requested")


def test_nothing_changes_after_sending() -> None:
    svc.check_not_sent(None)
    with pytest.raises(svc.ReportError) as e:
        svc.check_not_sent(SimpleNamespace())  # type: ignore[arg-type]
    assert e.value.status_code == 409


@pytest.mark.parametrize(
    ("ids", "found"), [([], set()), ([1, 2, 3, 4, 5, 6], {1, 2, 3, 4, 5, 6}), ([1, 9], {1})]
)
def test_bad_document_choices(ids, found) -> None:
    with pytest.raises(svc.ReportError):
        svc.check_documents(ids, found)


def test_text_limits() -> None:
    assert svc.check_text("  ok ", "x") == "ok"
    assert svc.check_text("", "x") is None
    with pytest.raises(svc.ReportError):
        svc.check_text("", "what needs changing", required=True)
    with pytest.raises(svc.ReportError):
        svc.check_text("x" * 501, "x")


def test_pack_documents_are_the_cover_plus_accepted_reports() -> None:
    pack = SimpleNamespace(cover_document_id=42)
    requests = [
        SimpleNamespace(status="accepted", document_ids=[46, 42]),
        SimpleNamespace(status="submitted", document_ids=[99]),
        SimpleNamespace(status="accepted", document_ids=[43]),
    ]
    assert svc.pack_document_ids(pack, requests) == [42, 46, 43]  # type: ignore[arg-type]
    assert svc.received(requests) == 3  # type: ignore[arg-type]


def test_sentences() -> None:
    assert (
        svc.sentence(
            "Hassan Zahran", "return", "January 2026 Board Meeting", who="CFO (Ali Jamshidi)", reason="Add Q4"
        )
        == "Hassan Zahran returned the CFO (Ali Jamshidi) report for the January 2026 Board Meeting: Add Q4"
    )
