# Weeks 9–10 — UAT with CTL (18–29 Jan)
Milestone M6

## Before day 1
- 15-minute onboarding call per user: sign in, set up 2-factor
- Each tester gets their role's scripts (printed or PDF) and how to report a problem

## UAT script format (one per scenario)
```
UAT-07  Director casts a vote
Role: Board director
Steps:
 1. Sign in. 2. On Home, select "Your vote is needed". 3. Read the motion. 4. Select "For".
 5. Tick "I confirm my vote". 6. Select "Cast my vote".
Expected: a message says your vote was recorded and when the motion closes.
Result: ☐ Pass ☐ Fail   Notes: ______
```

## Scenario groups (~40)
- Sign-in and 2-factor (5) · Home per persona (5) · Documents and viewer (4)
- Agenda (6) · Annotations and search (5) · Voting (7) · Minutes (5)
- Email (2) · Audit (1)

## Daily routine
- 9:00 — triage new reports with severity (Critical / High / Medium / Low)
- During the day — fix with Claude Code, review with Codex, merge
- 17:00 — deploy fixes to UAT; post a short "fixed today" note to CTL
- Critical: fix same day. High: next morning. Medium: within UAT. Low: backlog.

## Week 10 extras
- Training session for the secretary (60 min) and chair (30 min)
- One-page guide per role
- Handover notes: running the server, updates, backups, who to call

## Exit (sign-off)
- [ ] All scenarios passed or accepted with a workaround
- [ ] No open critical or high defects
- [ ] Restore drill repeated successfully
- [ ] CTL signs the UAT acceptance form
