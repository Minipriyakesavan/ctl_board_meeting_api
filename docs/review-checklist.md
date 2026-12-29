# Review checklist (every PR)

## Correctness
- [ ] Every acceptance criterion in the ticket is met
- [ ] Tests cover the happy path and each failure path
- [ ] `make check` passes in CI

## Permissions and privacy
- [ ] Every new endpoint checks role, ownership and meeting state
- [ ] A test exists for each role that should be denied (expects 403)
- [ ] Draft agendas only reach chair and secretary
- [ ] Private annotations never appear for other users, including in search
- [ ] Non-voting executives cannot cast votes

## Data
- [ ] Every change writes an audit event with a plain sentence
- [ ] Migration has a working downgrade
- [ ] No SQL built from strings; no SQL outside repositories/
- [ ] Uploads checked for type and size

## AI
- [ ] Only through llm_client; prompts in ai/prompts/
- [ ] No document text or prompts in logs
- [ ] Output saved as draft, needs human approval
- [ ] Output validated against a schema; failure handled gracefully

## Interface
- [ ] Matches the mockup in docs/design/
- [ ] Text ≥ 16px body, never < 14px; controls ≥ 50px tall
- [ ] Confirmation checkbox on important actions
- [ ] Error messages say what happened and what to do
- [ ] Works at 768px; keyboard usable; axe shows no serious issues

## Security
- [ ] No secrets in code; new config added to .env.example
- [ ] No new external network calls
