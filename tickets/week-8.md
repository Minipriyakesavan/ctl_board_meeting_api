# Week 8 — Home, email, audit, tablet; hardening (11–15 Jan)
Specs: docs/spec/07-home.md, docs/spec/09-notifications-audit.md · Milestone M5

## W8-01 Home (M)
Next meeting, persona-specific attention list, four status tiles that sum to the total + "Plan changed" tile, action items, search.

## W8-02 Email notifications (M)
All emails in spec 09 via CTL SMTP relay. Idempotent jobs; user preferences for reminders. Large-type HTML, titles and a link only.

## W8-03 Audit log screen and export (M)
Filter by person, meeting, date. Export CSV (and PDF, cuttable). 10,000 rows under 10 s.

## W8-04 Tablet and phone layouts (M)
Every screen at 768 px; phone (390 px) for Home, documents, voting. Visual baselines updated.

## W8-05 Full import (M)
Import the whole year on the CTL server; past minutes as approved; AI-extracted past actions confirmed by the secretary. Share the reconciliation report.

## W8-06 Hardening (L)
- Security: ZAP baseline, Bandit, pip-audit, npm audit, Gitleaks; manual 2-factor bypass, IDOR and prompt-injection tests
- Performance: Locust, 10 users × 3 headroom
- Accessibility: axe on every page, keyboard pass, 200% zoom
- Backup and restore drill on the CTL server

## W8-07 UAT environment ready (S)
10 UAT accounts, TLS, monitoring, UAT scripts final, onboarding calls booked.
Done when: every UAT entry criterion in the plan is ticked.
