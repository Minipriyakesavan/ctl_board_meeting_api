"""Live notes rules (spec 06 CR-01): pure, no database."""

from datetime import date

import pytest

from app.roster import DIRECTORS, PERSONAS
from app.schemas.live_notes import NotesData
from app.services import live_notes as svc

NAMES = {p: v["name"] for p, v in PERSONAS.items()}


def test_only_the_secretary_takes_notes() -> None:
    svc.require("sec", svc.SECRETARY)
    for p in PERSONAS:
        if p != "sec":
            with pytest.raises(svc.LiveNotesError) as e:
                svc.require(p, svc.SECRETARY)
            assert e.value.status_code == 404


def test_stale_and_locked_saves_are_refused() -> None:
    svc.check_save(3, 3, ended=False)
    with pytest.raises(svc.LiveNotesError) as e:
        svc.check_save(4, 3, ended=False)
    assert e.value.status_code == 409
    assert "changed on another device" in e.value.message
    with pytest.raises(svc.LiveNotesError) as e:
        svc.check_save(3, 3, ended=True)
    assert "locked" in e.value.message


@pytest.mark.parametrize(
    "data",
    [
        {"items": {"999": {}}},
        {"attendance": ["nobody"]},
        {"items": {"1": {"actions": [{"id": "a", "text": "x", "owner": "nobody"}]}}},
    ],
)
def test_unknown_items_and_people_are_refused(data) -> None:
    with pytest.raises(svc.LiveNotesError) as e:
        svc.validate(NotesData.model_validate(data), {"1", "2"}, set(PERSONAS))
    assert e.value.status_code == 400


def test_quorum_counts_directors_only() -> None:
    q = svc.quorum(["chair", "ellis", "ceo", "sec"], DIRECTORS)
    assert (q["present"], q["met"]) == (2, False)
    assert q["text"] == "2 of 5 voting directors present — quorum is 3 (not met yet)"
    assert svc.quorum(["chair", "ellis", "nair"], DIRECTORS)["met"] is True


def test_audit_only_meaningful_changes() -> None:
    old = {"attendance": ["chair"], "items": {"1": {"notes": "a", "decisions": [{"id": "d1", "text": "x"}]}}}
    new = {
        "attendance": ["chair", "ellis"],
        "items": {
            "1": {"notes": "a much longer note", "decisions": [], "actions": [{"id": "x1", "text": "t"}]}
        },
    }
    out = svc.audit_changes(old, new, "Jessica Donley", "January 2026 Board Meeting", NAMES, {"1": "Budget"})
    assert out == [
        "Jessica Donley marked Bob Grote present at the January 2026 Board Meeting",
        'Jessica Donley removed a decision from "Budget" at the January 2026 Board Meeting',
        'Jessica Donley recorded an action item on "Budget" at the January 2026 Board Meeting',
    ]
    # An empty decision row (clicked "Add decision", nothing typed yet) is not audited.
    blank = {
        **old,
        "items": {
            "1": {
                **old["items"]["1"],
                "decisions": [*old["items"]["1"]["decisions"], {"id": "d2", "text": " "}],
            }
        },
    }
    assert svc.audit_changes(old, blank, "J", "M", NAMES, {}) == []
    # Typing notes alone is not audited.
    same = {**old, "items": {"1": {**old["items"]["1"], "notes": "edited"}}}
    assert svc.audit_changes(old, same, "J", "M", NAMES, {}) == []


def test_sections_keep_notes_on_removed_items() -> None:
    published = [{"id": 1, "title": "Budget"}]
    out = svc.sections(published, {"items": {"1": {}, "7": {"notes": "kept"}}}, {"7": "Old item"})
    assert [i["key"] for i in out["items"]] == ["1"]
    assert out["removed"] == [{"key": "7", "title": "Old item"}]


def test_minutes_are_built_from_the_notes() -> None:
    data = {
        "attendance": ["chair", "ellis", "nair", "sec"],
        "items": {
            "1": {
                "notes": "Discussed the trustee.",
                "decisions": [{"id": "d", "text": "Retain the trustee."}, {"id": "e", "text": " "}],
                "actions": [{"id": "a", "text": "Sign the letter", "owner": "chair", "due": "2026-02-05"}],
            }
        },
    }
    m = svc.build_minutes(
        data, [{"id": 1, "title": "Trustee"}, {"id": 2, "title": "Budget"}], {}, PERSONAS, DIRECTORS
    )
    assert m["present"] == [
        "C.K. Satyapriya (Board chair)",
        "Jessica Donley (Board secretary)",
        "Bob Grote (Board member)",
        "Judy Huang (Board member)",
    ]
    assert m["apologies"] == ["John Rose", "Divya Gautam"]
    assert m["items"][0] == {
        "title": "Trustee",
        "notes": "Discussed the trustee.",
        "decisions": ["Retain the trustee."],
        "actions": [{"text": "Sign the letter", "owner": "C.K. Satyapriya", "due": "2026-02-05"}],
        "outcome": None,
        "ayes": [],
    }
    assert m["items"][1] == {
        "title": "Budget",
        "notes": "",
        "decisions": [],
        "actions": [],
        "outcome": None,
        "ayes": [],
    }
    assert m["quorum"].startswith("3 of 5")


# "Decision:" / "Action:" lines in the notes box go under the item (client request, 23 Dec 2026).
PEOPLE = {
    "chair": {"name": "C.K. Satyapriya", "role": "Board chair"},
    "cfo": {"name": "Ali Jamshidi", "role": "CFO"},
    "sec": {"name": "Jessica Donley", "role": "Board secretary"},
}


def test_decision_and_action_lines_are_read_from_the_notes() -> None:
    notes = "\n".join(
        [
            "Discussed the trustee options.",
            "- **Decision:** Retain Stephen C. James.",
            "Decided: Meet again in March",
            "The decision was postponed last time.",  # no "Decision:" at the start: plain notes
            "Action: Sign the letter - C.K. Satyapriya - by Jan 30",
            "1. Action item: Send the budget - CFO - due 2027-03-01",
            "Action: Call the bank - next week",  # neither a name nor a date: stays in the text
            "**Action**: Book the room - Jessica",
            "Decision:",  # nothing after it: left as it is
        ]
    )
    clean, decisions, actions = svc.from_notes("7", notes, PEOPLE, date(2026, 12, 23))
    assert clean == "Discussed the trustee options.\nThe decision was postponed last time.\nDecision:"
    assert decisions == ["Retain Stephen C. James.", "Meet again in March"]
    assert actions == [
        {
            "id": "note-7-1",
            "text": "Sign the letter",
            "owner": "chair",
            "owner_name": "C.K. Satyapriya",
            "due": "2027-01-30",
        },
        {
            "id": "note-7-2",
            "text": "Send the budget",
            "owner": "cfo",
            "owner_name": "Ali Jamshidi",
            "due": "2027-03-01",
        },
        {"id": "note-7-3", "text": "Call the bank - next week", "owner": None, "owner_name": "", "due": None},
        {
            "id": "note-7-4",
            "text": "Book the room",
            "owner": "sec",
            "owner_name": "Jessica Donley",
            "due": None,
        },
    ]


def test_a_date_without_a_year_is_the_next_one_after_the_meeting() -> None:
    _, _, (later, next_year) = svc.from_notes(
        "1", "Action: A - by Dec 30\nAction: B - by January 5", PEOPLE, date(2026, 12, 23)
    )
    assert (later["due"], next_year["due"]) == ("2026-12-30", "2027-01-05")


def test_the_minutes_show_them_under_the_item_next_to_the_ones_recorded_separately() -> None:
    data = {
        "attendance": [],
        "items": {
            "1": {
                "notes": "Talked.\nDecision: Go ahead\nAction: Draft the plan - CFO - by 2026-02-01",
                "decisions": [{"id": "d", "text": "Recorded before."}],
            }
        },
    }
    m = svc.build_minutes(data, [{"id": 1, "title": "Plan"}], {}, PEOPLE, [], date(2026, 1, 29))
    assert m["items"][0]["notes"] == "Talked."
    assert m["items"][0]["decisions"] == ["Recorded before.", "Go ahead"]
    assert m["items"][0]["actions"] == [
        {"text": "Draft the plan", "owner": "Ali Jamshidi", "due": "2026-02-01"}
    ]
