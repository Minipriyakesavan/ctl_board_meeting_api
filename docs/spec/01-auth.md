# Sign-in and accounts

## Rules
- Secretary creates accounts. User receives an email link to set a password (valid 48 hours).
- Password: at least 12 characters, checked against a common-password list. Argon2id.
- 2-factor TOTP is mandatory; set up on first sign-in with a QR code and 10 recovery codes.
- 5 failed attempts → locked 15 minutes. Message: "Too many attempts. Try again in 15 minutes or ask the secretary."
- Session: httpOnly, Secure, SameSite=Lax cookie. Idle timeout 30 minutes, absolute 12 hours.
- Secretary can reset a user's 2-factor; this is audited and the user is emailed.

## Acceptance criteria
- [ ] All 10 seeded personas can sign in with password + code
- [ ] Wrong code 5 times locks the account; audit event written
- [ ] Recovery code works once only
- [ ] After 30 minutes idle the next request returns 401 and the UI shows "You were signed out to keep your account safe. Please sign in again."
- [ ] Each role sees only its own menu items
- [ ] CSRF token required on every POST/PUT/PATCH/DELETE
