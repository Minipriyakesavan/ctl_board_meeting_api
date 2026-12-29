# 12-week schedule (9 Nov 2026 – 29 Jan 2027)

| Week | Dates | Focus | File |
|---|---|---|---|
| 0 | 9–13 Nov | Setup and discovery | week-0.md |
| 1 | 16–20 Nov | Sign-in and foundation | week-1.md |
| 2 | 23–27 Nov | Meetings, documents, import | week-2.md |
| 3 | 30 Nov–4 Dec | Agenda creation | week-3.md |
| 4 | 7–11 Dec | Annotations and search | week-4.md |
| 5 | 14–18 Dec | Voting and approvals | week-5.md |
| 6 | 21 Dec–1 Jan | Holiday buffer (2 calendar weeks) | week-6.md |
| 7 | 4–8 Jan | Minutes with AI | week-7.md |
| 8 | 11–15 Jan | Home, email, audit, tablet; hardening | week-8.md |
| 9–10 | 18–29 Jan | UAT with CTL | week-9-10.md |

## Daily rhythm (one developer + Claude Code + Codex)
- **Morning:** pick the next ticket. New Claude Code session → "Read CLAUDE.md and <spec>. Plan ticket <ID>. Don't code until I approve."
- **Midday:** approve plan → Claude Code writes tests, then code, runs `make check`, opens a PR.
- **Afternoon:** Codex reviews ("Review this PR using AGENTS.md and docs/review-checklist.md"). Fix, re-review, you merge.
- **End of day:** update the ticket checkbox; note blockers in `tickets/blockers.md`.
- **Friday:** deploy to staging, record a 5-minute demo for CTL, run the weekly checks below.

## Weekly checks (every Friday)
- [ ] All tickets for the week merged or moved with a reason
- [ ] CI green on main; coverage targets met
- [ ] Staging deployed and smoke-tested as director, CEO and secretary
- [ ] Demo sent to CTL; questions logged
- [ ] Next week's tickets re-read and adjusted

## Ticket sizes
S = under half a day · M = about a day · L = two days (split if bigger)

## Milestones
- **M1 (20 Nov):** all 10 personas sign in with 2-factor
- **M2 (4 Dec):** secretary builds and publishes the Q4 agenda
- **M3 (18 Dec):** full vote journey works — feature-complete except minutes
- **M4 (8 Jan):** AI minutes pass the 90% evaluation gate
- **M5 (15 Jan):** UAT entry criteria met
- **M6 (29 Jan):** CTL sign-off

## If time runs short, cut in this order
1. Phone layout (keep tablet)
2. AI ranking in "Suggest agenda" (keep rule-based)
3. Audit export to PDF (keep CSV)
4. Comment reply threads (keep single comments)

## Change request CR-01
Full board cycle (executive reports, agenda lead time, live minutes) — tickets/cr-01.md, about 13 working days plus CTL UAT. Behind `FEATURE_BOARD_CYCLE`; see docs/decisions/0007.
