"""Agenda rules (spec 03 + CR-01): pure, no database."""

from datetime import date

import pytest

from app.services import agenda as svc


@pytest.mark.parametrize("persona", ["ceo", "coo", "cfo", "cio", "cgo", "ellis", "greene", "nair", "abbott"])
def test_only_chair_and_secretary_edit_everyone_else_gets_404(persona) -> None:
    svc.require_editor("chair")
    svc.require_editor("sec")
    with pytest.raises(svc.AgendaError) as e:
        svc.require_editor(persona)
    assert e.value.status_code == 404


@pytest.mark.parametrize(
    ("title", "presenter", "minutes", "item_type"),
    [
        ("  ", "C.K. Satyapriya", 10, "decision"),
        ("Budget", "  ", 10, "decision"),
        ("Budget", "C.K. Satyapriya", 0, "decision"),
        ("Budget", "C.K. Satyapriya", 241, "decision"),
        ("Budget", "C.K. Satyapriya", 10, "vote"),
    ],
)
def test_bad_items_are_refused(title, presenter, minutes, item_type) -> None:
    with pytest.raises(svc.AgendaError) as e:
        svc.clean_item(title, presenter, minutes, item_type)
    assert e.value.status_code == 400


def test_item_is_trimmed() -> None:
    assert svc.clean_item(" Budget ", " Ali Jamshidi ", 15, "report") == (
        "Budget",
        "Ali Jamshidi",
        15,
        "report",
    )


def test_start_times_run_from_the_meeting_start() -> None:
    items = [{"minutes": 5}, {"minutes": 30}, {"minutes": 15}]
    timed = svc.with_times(items, "13:00")
    assert [(i["start_time"], i["end_time"]) for i in timed] == [
        ("1:00 PM", "1:05 PM"),
        ("1:05 PM", "1:35 PM"),
        ("1:35 PM", "1:50 PM"),
    ]
    # Reordering changes every start time after the move.
    moved = svc.with_times([items[1], items[0], items[2]], "13:00")
    assert [i["start_time"] for i in moved] == ["1:00 PM", "1:30 PM", "1:35 PM"]
    assert svc.time_range(items, "13:00") == "1:00 PM – 1:50 PM"
    assert svc.time_range([], "13:00") is None


@pytest.mark.parametrize(
    ("now", "late", "text"),
    [
        (date(2026, 1, 5), False, "Publish by January 15, 2026 so the board has two weeks to prepare."),
        (date(2026, 1, 15), False, "Publish by January 15, 2026 so the board has two weeks to prepare."),
        (date(2026, 1, 16), True, "The agenda is 1 day late. Publish it as soon as it is ready."),
        (date(2026, 1, 17), True, "The agenda is 2 days late. Publish it as soon as it is ready."),
    ],
)
def test_publish_by_line_on_time_due_and_late(now, late, text) -> None:
    line = svc.publish_line(date(2026, 1, 15), 14, now)
    assert (line["late"], line["text"]) == (late, text)


def test_lead_text() -> None:
    assert svc.lead_text(21) == "three weeks"
    assert svc.lead_text(10) == "10 days"


@pytest.mark.parametrize(("frm", "to"), [(-1, 0), (0, 3), (3, 0)])
def test_moves_out_of_range_are_refused(frm, to) -> None:
    with pytest.raises(svc.AgendaError):
        svc.check_move(3, frm, to)


def test_lead_days_range() -> None:
    svc.check_lead_days(14)
    with pytest.raises(svc.AgendaError):
        svc.check_lead_days(0)


def test_sentences() -> None:
    assert (
        svc.sentence("C.K. Satyapriya", "republish", "January 2026 Board Meeting", version=2)
        == "C.K. Satyapriya republished the January 2026 Board Meeting agenda (version 2)"
    )
