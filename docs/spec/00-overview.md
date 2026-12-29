# Overview

## Users and roles
| Role | Count | Votes | Edits agenda | Approves minutes | Takes live notes | Submits report | Consolidates reports |
|---|---|---|---|---|---|---|---|
| Board chair | 1 | Yes (director) | Yes (owns it) | No | No | No | No |
| Secretary | 1 | No | Yes | Yes | Yes | No | No |
| Directors | 4 | Yes | No | No | No | No | No |
| CEO, COO | 2 | No | No | No | No | Yes | Yes |
| CFO, CIO | 2 | No | No | No | No | Yes | No |

The last three columns come from change request CR-01 (spec 10, and the CR-01 sections of specs 03 and 06). They apply only when `FEATURE_BOARD_CYCLE` is on.

The chair counts as one of the 5 voting directors. Quorum is 3 of 5 (confirm with CTL — see Open questions).

> Confirm the exact list with CTL. The mockup used: CEO, COO, CFO, CIO, chair, secretary, 5 board members. If the chair is in addition to 5 members, voting directors = 6 and quorum must be revisited.

## Meeting lifecycle
`draft agenda → agenda published → meeting held → minutes drafted → minutes approved`

With CR-01 the full board cycle is:
`reports requested → reports submitted → consolidated by CEO/COO → sent to chair → draft agenda (reports linked) → agenda published (lead time before the meeting) → meeting held (secretary takes live notes) → minutes drafted → minutes approved → minutes added to the next meeting's pack`

## Demo / seed data (used in tests and staging)
- "Today" for seeded tests: 23 October 2026 (freeze time in tests)
- Q3 2026 meeting: 18 September 2026 — held, minutes awaiting approval
- Q4 2026 meeting: 19 November 2026 — agenda in draft
- Open motion: closes Friday 6 November 2026, quorum 3 of 5
- Action items from Q3 show "From the Q3 2026 meeting" until minutes are approved, then "From the approved Q3 2026 minutes"

## Persona messages (must match exactly)
- Voting director with an open motion: "Your vote is needed"
- Non-voting executive: "You can follow but not vote"

## Open questions for CTL
See the development plan section 9. Do not guess answers — use the defaults below and leave a TODO linked to this file.
- Quorum: 3 of 5 for all motions; no special resolutions
- Votes can be changed until the motion closes
- Everything retained; audit log never deleted
- (CR-01, **blocking** W7-05 change, W7-06 change, CR-11, CR-12) Who approves minutes? Question sent to CTL: "After a meeting, does the secretary finalise the minutes, or does the board confirm them at the next meeting? If the board confirms and asks for changes, should the secretary be able to edit and resubmit?" CTL's wording ("uploaded for the next meeting for preview") points to the board model. Default until answered: secretary approves (release 1 behaviour). CR-08 to CR-10 do not depend on the answer. Both models are written out in spec 06, CR-01 section.
- (CR-01) Agenda lead time: default 21 days before the meeting
- (CR-01) Report due date: default 7 days before the agenda lead time
- (CR-01) Do the CEO and COO both consolidate, or one per meeting? Default: both can
