# Week 1 — sign-in and foundation (16–20 Nov)
Spec: docs/spec/01-auth.md, docs/spec/00-overview.md

## W1-01 Users, roles, seed
Models users and roles, Alembic migration, `make seed` creating the 10 personas and demo meetings from 00-overview.md.

## W1-02 Audit log
`audit_events` table (append-only), write_audit helper, DB role without UPDATE/DELETE on it. Tests.

## W1-03 Password sign-in and sessions
Argon2id, lockout, server-side sessions, CSRF, idle and absolute timeouts.

## W1-04 TOTP 2-factor
Setup with QR, verify, 10 recovery codes, secretary reset (audited, emailed).

## W1-05 Permission layer
`require(role|predicate)` dependency; helper to generate the "every role × endpoint" test matrix.

## W1-06 App shell
Signed-in layout matching the mockup header, role-based menu, sign-out, idle-timeout message.
Done when: Playwright signs in as director, CEO and secretary and sees the right menus.
