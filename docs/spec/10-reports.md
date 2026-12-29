# Executive reports (change request CR-01)

Added after CTL's review of the prototype (November 2026). See docs/decisions/0007-board-cycle-change-request.md.
Behind the feature flag `FEATURE_BOARD_CYCLE` (default off) until CTL signs off.

## Why
Before each board meeting the C-suite send their reports to the CEO or COO. The CEO or COO consolidates them and passes them to the chair, who makes them part of the agenda.

## Roles
| Role | Submits a report | Consolidates reports | Links reports to the agenda |
|---|---|---|---|
| CFO, CIO | Yes | No | No |
| CEO, COO | Yes | Yes | No |
| Board chair | No | No | Yes |
| Secretary | No | No | Yes (helps the chair) |
| Directors | No | No | No |

> Confirm with CTL: whether the CEO and COO both consolidate, or only one of them per meeting. Default: both can; whoever forwards first is recorded.

## Report request
- Created automatically for each executive when a meeting is created (or by the secretary for an existing meeting).
- Backfill on go-live: only for meetings in the future. It sends no emails. Reminders whose date has already passed are skipped, not sent late.
- Due date = meeting date − agenda lead time − 7 days (configurable per meeting). Example: Q4 meeting 19 November 2026, lead time 21 days → reports due 22 October 2026.

## States
`requested → submitted → returned (optional) → consolidated → sent to chair`

- **requested** — the executive sees "Your Q4 2026 report is due on 22 October".
- **submitted** — the executive uploads one or more files (same type and size rules as spec 02) and a short summary (max 500 characters). They can replace files until it is consolidated.
- **returned** — the CEO/COO sends it back with a reason ("Please add the Q3 cash flow figures"). The executive resubmits.
- **consolidated** — the CEO/COO has accepted it into the pack. They may also upload a consolidated cover document.
- **sent to chair** — the CEO/COO forwards the pack (confirmation checkbox). From then on, reports are read-only for executives.

## Visibility
- An executive sees only their own report until it is sent to the chair.
- The CEO/COO sees all reports for the meeting.
- Chair and secretary see the pack once it is sent to the chair.
- Directors see a report only once it is linked to a **published** agenda item. Before that they get 404 (same rule as draft agendas).
- These rules apply on **every** path, not only the reports screens: full-text search (W2-05), annotations (spec 04), AI inputs (Suggest agenda, minutes drafts) and the release 1 meeting document lists. Report files are excluded from each of them unless the viewer may see the report. Implement the check once, in the repository layer, and call it from every path.

## Linking to the agenda
- In the agenda editor (spec 03), the chair or secretary can attach any report from the pack to an agenda item. It then appears as a linked paper.
- A report can be linked to more than one item.

## Acceptance criteria
- [ ] Creating the Q4 2026 meeting creates report requests for CEO, COO, CFO and CIO with the right due date
- [ ] CFO uploads a report; CIO, directors and the chair cannot see it (API returns 404); the CEO and COO can
- [ ] CEO returns a report with a reason; CFO sees the reason and resubmits
- [ ] Sending to the chair requires the confirmation checkbox; the API rejects it without `confirmed: true`
- [ ] After sending, executive edit attempts return 409
- [ ] Chair links the CFO report to an agenda item; directors see it only after the agenda is published
- [ ] Every state change writes an audit sentence ("Ravi Kumar sent the Q4 2026 reports to the chair")
- [ ] A director searching for a word in an unpublished report gets no result; the same report is not offered for annotation, not sent to the AI, and not in the meeting's document list (one test per path)
- [ ] Backfill creates requests for future meetings only and sends no email
- [ ] Before go-live, with `FEATURE_BOARD_CYCLE=false`, none of these menus or endpoints exist (endpoints return 404) and existing journeys are unchanged
- [ ] After go-live, turning the flag off hides the reports screens and stops report jobs, but reports already linked to agenda items stay visible as papers
