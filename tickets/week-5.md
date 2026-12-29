# Week 5 — voting and approvals (14–18 Dec)
Spec: docs/spec/05-voting.md · Milestone M3

## W5-01 Motion model (S)
Motion text, linked papers, close time (stored UTC, shown in APP_TIMEZONE), quorum, status. Votes table, unique per director.

## W5-02 Tally service (M)
Pure function: votes + rules → Passed / Not passed / No quorum. Table-driven tests for every combination; property test that counts always sum.

## W5-03 Create motion — secretary (M)
Form with close date picker, quorum default 3 of 5, linked papers. Emails directors.

## W5-04 Cast vote — directors (M)
"Your vote is needed" banner; For / Against / Abstain as large buttons; ConfirmCheckbox; change vote until close. Non-voters see "You can follow but not vote" and no buttons; API returns 403 and audits the attempt.

## W5-05 Live tally — secretary (S)
Who has voted (not how, until close), quorum progress, time left. Polls every 15 s.

## W5-06 Auto-close job (M)
Scheduler closes motions at close time, computes result, emails all users; 24-hour reminder to directors who haven't voted.
Done when: frozen-clock tests cover close at exact time and time-zone boundaries.

## W5-07 Plan change link (S)
Passed motion can create a plan change; both link to each other; "Plan changed" tile counts it.
Done when: Playwright vote journey passes for director, CEO and secretary.
