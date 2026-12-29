# Email notifications and audit log

## Emails (CTL SMTP relay, plain large-type HTML, one link back)
- Agenda published — all users
- Motion opened — directors; reminder 24 hours before close to directors who haven't voted
- Motion closed with result — all users
- Minutes ready for review — secretary; minutes approved — all users
- Action item due in 3 days — owner
- Account events (password set, 2-factor reset) — that user
- (CR-01) Report requested — that executive; reminder 3 days before due; report returned — that executive
- (CR-01) All reports received — CEO and COO; reports sent to the chair — chair and secretary
- (CR-01) Agenda publish-by reminders — chair and secretary (7 and 2 days before); agenda republished — all users
Each user can turn off reminders, not account emails. Emails contain no confidential content — only titles and a link.

## Audit log
- Append-only table. Who, what, when, IP, plain sentence.
- Secretary and chair can filter by person, meeting, date and export CSV or PDF.

## Acceptance criteria
- [ ] Each email above is sent once (idempotent jobs) and logged
- [ ] Audit rows cannot be updated or deleted (DB permission + test)
- [ ] Export of 10,000 rows completes under 10 seconds
