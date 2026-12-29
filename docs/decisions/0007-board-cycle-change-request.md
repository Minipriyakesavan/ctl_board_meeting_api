# Change request CR-01: full board cycle, added without disturbing release 1

Status: accepted (November 2026)

## Context
CTL reviewed the prototype and asked for three workflows that release 1 did not cover:
1. The secretary takes notes during the meeting; these become the minutes, which are previewed at the next meeting.
2. The chair prepares the agenda and shares it with the board a few weeks before the meeting.
3. The C-suite send reports to the CEO/COO, who consolidate them for the chair to include in the agenda.

Release 1 tickets (weeks 0–8) are built and deployed. This change must not break them.

## Decision
- Specs: new docs/spec/10-reports.md; "CR-01 additions" sections in specs 03, 06 and 07; new rows in specs 00 and 09. Release 1 rules are not rewritten.
- Feature flag `FEATURE_BOARD_CYCLE` (default `false`). Off before go-live: the app behaves exactly as release 1, and new endpoints return 404 (after go-live, see Consequences). On in staging first; on in production only after CTL signs off.
- Database: additive migrations only — new tables, new nullable columns. No renamed, dropped or repurposed columns. Every migration has a tested downgrade and is run on a copy of production first.
- Permissions: new permissions (`submit_report`, `consolidate_report`, `take_live_notes`) added to existing roles. No existing permission is changed.
- Tickets live in tickets/cr-01.md. Release 1 ticket files are not edited.
- Release 1 Playwright journeys are the regression gate: they must pass unchanged with the flag off and on.

## Consequences
- Before go-live, the flag off means release 1 exactly.
- After go-live, rollback means turning the flag off — never a downgrade, because CR-01 tables then hold real data. Flag off hides the new screens and every CR-01 job checks the flag and does nothing. Data CR-01 already wrote into release 1 objects (reports linked as agenda papers, minutes added to a meeting) stays visible. Downgrades are for staging only.
- Staging sends all email to Mailpit only. When production data is copied to staging, every email address is replaced (e.g. user-17@staging.invalid) before the app starts.
- The flag is removed in a clean-up ticket after CTL sign-off.
- Open questions (who approves minutes, lead time, report due date, CEO/COO consolidation) use the defaults in 00-overview.md until CTL answers.
