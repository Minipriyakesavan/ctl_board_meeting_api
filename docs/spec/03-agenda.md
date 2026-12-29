# Agenda creation

## Rules
- Chair and secretary edit. Others see the agenda only once published.
- Items: title, presenter, minutes allotted, linked papers, type (information / discussion / decision).
- Drag to reorder; keyboard alternative (Move up / Move down buttons).
- Running total of time shown against meeting length; warning when over.
- "Suggest agenda" proposes items from: open action items, plan changes since the last meeting, standing items. Each suggestion shows why ("Open action from Q3 2026: …"). Nothing is added without a click.
- Publish requires the confirmation checkbox. Publishing emails all 10 users.

## Acceptance criteria
- [ ] Secretary builds the Q4 2026 agenda end to end
- [ ] Director requesting a draft agenda gets 404 (not 403 — don't reveal it exists)
- [ ] Reordering updates start times for every item
- [ ] Over-time warning appears when total exceeds meeting length
- [ ] Suggestions include every open Q3 action item
- [ ] Publish button disabled until checkbox ticked; API rejects without confirmed: true

## CR-01 additions (behind `FEATURE_BOARD_CYCLE`)
The chair owns the agenda; the secretary can help. Nothing above changes.

### Publish lead time
- Each meeting has a "publish agenda by" date = meeting date − lead time (default 21 days; chair or secretary can change it per meeting).
- The agenda editor shows: "Publish by 29 October 2026 so the board has three weeks to prepare."
- Reminder email to the chair and secretary 7 days and 2 days before the publish-by date if the agenda is still a draft.
- After the publish-by date the line turns amber: "The agenda is 2 days late. Publish it as soon as it is ready." Publishing late is allowed.

### Reports in the agenda
- The editor has a "Reports from the executives" panel listing the pack sent by the CEO/COO (spec 10), with each report's status.
- The chair attaches a report to an item with one click; it becomes a linked paper. Reports not yet sent to the chair are shown as "Not yet received" and cannot be attached.
- "Suggest agenda" also suggests one item per received report ("CFO report received on 21 October").

### Republishing
- Editing a published agenda creates a new version. Republishing (confirmation checkbox) emails all users "The agenda for the Q4 2026 meeting was updated" with a link. The previous version stays viewable.

### Acceptance criteria (CR-01)
- [ ] Publish-by date shown and calculated from the lead time; changing the lead time updates it
- [ ] Reminders sent once each (idempotent) and only while the agenda is a draft
- [ ] Chair attaches a received report to an item; directors cannot see it until publish
- [ ] Unreceived reports cannot be attached (API returns 409)
- [ ] Republishing keeps the earlier version and emails all users once
- [ ] With the flag off, the editor looks and behaves exactly as before
