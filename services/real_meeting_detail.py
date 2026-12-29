"""Real agenda items and decisions for the 4 real CTL-Docs meetings — direct transcription from
the real agenda documents and minutes (not LLM-generated), per the same "extract directly from
the documents" approach as PERSONAS and PLAN_ITEMS. Each decision's outcome ("carried
unanimously") is a stated fact, not inferred — a unanimous motion's tally is the real count of
statutory directors present and voting for it, with no dissent or abstention recorded.

Keyed by the real meeting's slug id (see app/services/real_meetings.py).
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, TypedDict, cast


class AgendaItem(TypedDict):
    id: str
    title: str
    presenter: str  # real name, not a persona id — some presenters (e.g. outside advisors) aren't personas
    minutes: int
    type: str  # "decision" | "discussion" | "report" | "information"


class Decision(TypedDict):
    id: str
    agenda_id: str
    title: str
    proposer: str
    seconder: str
    outcome: str  # "Carried" | "Carried with minor changes"
    for_count: int
    against_count: int
    abstain_count: int


# Each real agenda document states the meeting's start time ("starting at 1 PM", "beginning at
# 12:00 PM") — not inferred. Per-item start/end clock times are computed by running a clock
# forward from this real start time through each item's real duration (`minutes`), since the
# source documents give durations, not per-item clock times (except isolated exceptions like a
# named "Executive Session (1:00-2:00)" slot, which this still approximates via duration).
MEETING_START_TIME: dict[str, str] = {
    "1st-board-meeting-february-11-2025": "13:00",
    "2nd-board-meeting-may-1-2025": "12:00",
    "3rd-board-meeting-july-30-2025": "13:00",
    "4th-board-meeting-nov-19-2025": "13:00",
}

REAL_AGENDA: dict[str, list[AgendaItem]] = {
    "1st-board-meeting-february-11-2025": [
        {
            "id": "a1",
            "title": "Approval of Agenda",
            "presenter": "C.K. Satyapriya",
            "minutes": 5,
            "type": "decision",
        },
        {
            "id": "a2",
            "title": "Approval of Minutes from Board Meeting on December 4, 2024",
            "presenter": "C.K. Satyapriya",
            "minutes": 5,
            "type": "decision",
        },
        {
            "id": "a3",
            "title": "Resolution for Signing Authority for New CEO and Officers",
            "presenter": "C.K. Satyapriya",
            "minutes": 10,
            "type": "decision",
        },
        {
            "id": "a4",
            "title": "Presentation of Benchmarks vs. AEC Survey",
            "presenter": "Farah El Mosleh",
            "minutes": 15,
            "type": "report",
        },
        {
            "id": "a5",
            "title": "Presentation of 2025 Budget vs. Prior Years",
            "presenter": "Ali Jamshidi",
            "minutes": 30,
            "type": "decision",
        },
        {
            "id": "a6",
            "title": "Status Reports by Various C-Suite Executives",
            "presenter": "Paul Mattox",
            "minutes": 30,
            "type": "report",
        },
        {
            "id": "a7",
            "title": "Approval for 100% Vesting of Facility Manager, Joe Hakim",
            "presenter": "C.K. Satyapriya",
            "minutes": 10,
            "type": "decision",
        },
        {
            "id": "a8",
            "title": "Presentation of IRH Budget and Plans",
            "presenter": "Joe Hakim",
            "minutes": 15,
            "type": "report",
        },
        {
            "id": "a9",
            "title": "New Albany Building Status and Plans",
            "presenter": "C.K. Satyapriya",
            "minutes": 30,
            "type": "report",
        },
        {
            "id": "a10",
            "title": "Projection of ESOP Cash Needs for the Next 5 Years",
            "presenter": "Ali Jamshidi",
            "minutes": 30,
            "type": "discussion",
        },
        {
            "id": "a11",
            "title": "Approval of Performance Bonus Pool for FY2024",
            "presenter": "C.K. Satyapriya",
            "minutes": 10,
            "type": "decision",
        },
        {
            "id": "a12",
            "title": "Discussion of Future Board Meeting Agenda / Review of Board Duties",
            "presenter": "C.K. Satyapriya",
            "minutes": 15,
            "type": "discussion",
        },
    ],
    "2nd-board-meeting-may-1-2025": [
        {
            "id": "a1",
            "title": "Approval of the Agenda",
            "presenter": "C.K. Satyapriya",
            "minutes": 5,
            "type": "decision",
        },
        {
            "id": "a2",
            "title": "Approval of Last Two Meeting Minutes (Dec 4, 2024 and Feb 11, 2025)",
            "presenter": "C.K. Satyapriya",
            "minutes": 10,
            "type": "decision",
        },
        {
            "id": "a3",
            "title": "Presentation of the Draft Financial Statement for FY2024",
            "presenter": "John Troyer",
            "minutes": 60,
            "type": "decision",
        },
        {
            "id": "a4",
            "title": "Discussion of the Special Project (CTL International, Inc.)",
            "presenter": "John Troyer",
            "minutes": 20,
            "type": "discussion",
        },
        {
            "id": "a5",
            "title": "Presentation of Stock Valuation",
            "presenter": "Brian Bornino",
            "minutes": 45,
            "type": "report",
        },
        {
            "id": "a6",
            "title": "Discussion on ESOP Contribution / Dividend Distribution Methodology",
            "presenter": "Ali Jamshidi",
            "minutes": 30,
            "type": "decision",
        },
        {
            "id": "a7",
            "title": "Discussion on ESOP Contribution Amount for 2024",
            "presenter": "Ali Jamshidi",
            "minutes": 15,
            "type": "decision",
        },
        {
            "id": "a8",
            "title": "Discussion of Segregation, Distribution and Non-Responsive Accounts Administration",
            "presenter": "C.K. Satyapriya",
            "minutes": 15,
            "type": "discussion",
        },
        {
            "id": "a9",
            "title": "Approval of Resolution of ESOP Plan Update & Possible Change of ESOP Attorney",
            "presenter": "C.K. Satyapriya",
            "minutes": 10,
            "type": "decision",
        },
        {
            "id": "a10",
            "title": "Financial Performance — First Quarter 2025",
            "presenter": "Ali Jamshidi",
            "minutes": 10,
            "type": "report",
        },
        {
            "id": "a11",
            "title": "Discussion of Various Status Reports",
            "presenter": "Hassan Zahran",
            "minutes": 20,
            "type": "report",
        },
    ],
    "3rd-board-meeting-july-30-2025": [
        {
            "id": "a1",
            "title": "Executive Session Discussion of IRH and Resolution",
            "presenter": "Ali Jamshidi",
            "minutes": 15,
            "type": "decision",
        },
        {
            "id": "a2",
            "title": "Approval of the Agenda",
            "presenter": "C.K. Satyapriya",
            "minutes": 5,
            "type": "decision",
        },
        {
            "id": "a3",
            "title": "Approval of Minutes of the Last Board Meeting (May 1, 2025)",
            "presenter": "C.K. Satyapriya",
            "minutes": 5,
            "type": "decision",
        },
        {
            "id": "a4",
            "title": "Change in Name of Vector Engineers, Inc. (DBA CTL Engineering)",
            "presenter": "C.K. Satyapriya",
            "minutes": 10,
            "type": "decision",
        },
        {
            "id": "a5",
            "title": "Presentation of Financial Status with Benchmarks & First Half Performance",
            "presenter": "Ali Jamshidi",
            "minutes": 30,
            "type": "report",
        },
        {
            "id": "a6",
            "title": "Status of the Company",
            "presenter": "Hassan Zahran",
            "minutes": 15,
            "type": "report",
        },
        {
            "id": "a7",
            "title": "Additional Contribution to ESOP for Doug Batt",
            "presenter": "C.K. Satyapriya",
            "minutes": 5,
            "type": "decision",
        },
        {
            "id": "a8",
            "title": "Presentation of New Business Plan (CTL Infrastructure Solutions)",
            "presenter": "Jimmy Wriston",
            "minutes": 75,
            "type": "discussion",
        },
    ],
    "4th-board-meeting-nov-19-2025": [
        {
            "id": "a1",
            "title": "Approval of the Agenda",
            "presenter": "C.K. Satyapriya",
            "minutes": 5,
            "type": "decision",
        },
        {
            "id": "a2",
            "title": "Approval of Minutes of the Last Board Meeting (July 30, 2025)",
            "presenter": "C.K. Satyapriya",
            "minutes": 5,
            "type": "decision",
        },
        {
            "id": "a3",
            "title": "Resolution to Approve Engagement of Transaction Trustee",
            "presenter": "John Rose",
            "minutes": 5,
            "type": "decision",
        },
        {
            "id": "a4",
            "title": "Strategic Plan Update (Six Initiatives)",
            "presenter": "Hassan Zahran",
            "minutes": 30,
            "type": "report",
        },
        {
            "id": "a5",
            "title": "Establish a Policy to Respond to Unsolicited Offers to Purchase",
            "presenter": "C.K. Satyapriya",
            "minutes": 30,
            "type": "discussion",
        },
        {
            "id": "a6",
            "title": "Board Succession Plan and Addition of Board Member",
            "presenter": "C.K. Satyapriya",
            "minutes": 30,
            "type": "discussion",
        },
        {
            "id": "a7",
            "title": "Presentation of Financial Status Until September 30, 2025",
            "presenter": "Ali Jamshidi",
            "minutes": 15,
            "type": "report",
        },
        {
            "id": "a8",
            "title": "Status of the Company",
            "presenter": "Hassan Zahran",
            "minutes": 15,
            "type": "report",
        },
        {
            "id": "a9",
            "title": "Approval of Year-End Gift Certificates",
            "presenter": "C.K. Satyapriya",
            "minutes": 5,
            "type": "decision",
        },
        {
            "id": "a10",
            "title": "IRH Status Update",
            "presenter": "Joe Hakim",
            "minutes": 10,
            "type": "report",
        },
        {
            "id": "a11",
            "title": "Next Year's Calendar and Agenda Items for the 4 Meetings",
            "presenter": "C.K. Satyapriya",
            "minutes": 10,
            "type": "information",
        },
        {
            "id": "a12",
            "title": "Status Update: New Venture, Slip Repair and Soil Nails Construction",
            "presenter": "Hassan Zahran",
            "minutes": 10,
            "type": "report",
        },
        {
            "id": "a13",
            "title": "Potential Acquisition of DMP Engineers and Surveyors (Greensboro, NC)",
            "presenter": "Hassan Zahran",
            "minutes": 15,
            "type": "discussion",
        },
        {
            "id": "a14",
            "title": "Compensation Strategies — Benefits and Incentives",
            "presenter": "C.K. Satyapriya",
            "minutes": 15,
            "type": "discussion",
        },
    ],
}

# Only substantive decisions — routine "approve the agenda"/"approve minutes"/"adjourn" motions
# are real too (see REAL_AGENDA) but add no insight as a standalone "decision" record.
# for_count = statutory directors present and voting (the real attendance list for that
# meeting); "carried unanimously" is a stated fact, so against/abstain are 0 unless the minutes
# say otherwise.
REAL_DECISIONS: dict[str, list[Decision]] = {
    "1st-board-meeting-february-11-2025": [
        {
            "id": "d1",
            "agenda_id": "a5",
            "title": "Approve the 2025 budget as presented",
            "proposer": "Bob Grote",
            "seconder": "John Rose",
            "outcome": "Carried",
            "for_count": 4,
            "against_count": 0,
            "abstain_count": 0,
        },
        {
            "id": "d2",
            "agenda_id": "a7",
            "title": "Approve 100% vesting of Facility Manager, Joe Hakim",
            "proposer": "Bob Grote",
            "seconder": "John Rose",
            "outcome": "Carried",
            "for_count": 4,
            "against_count": 0,
            "abstain_count": 0,
        },
    ],
    "2nd-board-meeting-may-1-2025": [
        {
            "id": "d1",
            "agenda_id": "a3",
            "title": "Approve the FY2024 Financial Statements, with ESOP-related modifications",
            "proposer": "John Rose",
            "seconder": "Judy Huang",
            "outcome": "Carried",
            "for_count": 5,
            "against_count": 0,
            "abstain_count": 0,
        },
        {
            "id": "d2",
            "agenda_id": "a9",
            "title": "Authorize C.K. Satyapriya to sign the ESOP Plan update resolution",
            "proposer": "Divya Gautam",
            "seconder": "John Rose",
            "outcome": "Carried",
            "for_count": 5,
            "against_count": 0,
            "abstain_count": 0,
        },
        {
            "id": "d3",
            "agenda_id": "a7",
            "title": "Approve a $3,550,000 additional contribution to the ESOP",
            "proposer": "Divya Gautam",
            "seconder": "John Rose",
            "outcome": "Carried",
            "for_count": 5,
            "against_count": 0,
            "abstain_count": 0,
        },
        {
            "id": "d4",
            "agenda_id": "a7",
            "title": "Pre-fund the ESOP up to $1,000,000 for 2025",
            "proposer": "Divya Gautam",
            "seconder": "John Rose",
            "outcome": "Carried",
            "for_count": 5,
            "against_count": 0,
            "abstain_count": 0,
        },
    ],
    "3rd-board-meeting-july-30-2025": [
        {
            "id": "d1",
            "agenda_id": "a1",
            "title": "Approve management's decision to dissolve Integrity Real Estate Holdings, LLC (IRH)",
            "proposer": "John Rose",
            "seconder": "Divya Gautam",
            "outcome": "Carried",
            "for_count": 5,
            "against_count": 0,
            "abstain_count": 0,
        },
        {
            "id": "d2",
            "agenda_id": "a7",
            "title": "Pre-fund the 2025 ESOP contribution to pay Doug Batt's ESOP death benefit",
            "proposer": "Bob Grote",
            "seconder": "John Rose",
            "outcome": "Carried",
            "for_count": 5,
            "against_count": 0,
            "abstain_count": 0,
        },
    ],
    "4th-board-meeting-nov-19-2025": [
        {
            "id": "d1",
            "agenda_id": "a3",
            "title": "Approve the resolution to retain Stephen C. James as transactional trustee",
            "proposer": "Bob Grote",
            "seconder": "Divya Gautam",
            "outcome": "Carried",
            "for_count": 5,
            "against_count": 0,
            "abstain_count": 0,
        },
    ],
}


def _fmt(t: datetime) -> str:
    return f"{t.strftime('%I').lstrip('0') or '12'}:{t.strftime('%M %p')}"


def get_agenda(meeting_id: str) -> list[dict[str, Any]]:
    items = [dict(a) for a in REAL_AGENDA.get(meeting_id, [])]
    start = MEETING_START_TIME.get(meeting_id)
    if not start:
        return items
    clock = datetime.strptime(start, "%H:%M")
    for item in items:
        item["start_time"] = _fmt(clock)
        clock += timedelta(minutes=cast(int, item["minutes"]))
        item["end_time"] = _fmt(clock)
    return items


def get_meeting_time_range(meeting_id: str) -> str | None:
    """Real stated start time through the end of the real last agenda item's duration."""
    start = MEETING_START_TIME.get(meeting_id)
    items = REAL_AGENDA.get(meeting_id)
    if not start or not items:
        return None
    clock = datetime.strptime(start, "%H:%M")
    end = clock + timedelta(minutes=sum(i["minutes"] for i in items))
    return f"{_fmt(clock)} – {_fmt(end)}"


def get_decisions(meeting_id: str) -> list[dict[str, Any]]:
    return [dict(d) for d in REAL_DECISIONS.get(meeting_id, [])]
