# Voting and approvals

## Rules
- Secretary creates a motion: text, linked papers, close date/time, quorum (default 3 of 5).
- Only voting directors vote: For / Against / Abstain. Can change until close.
- Executives see the motion and the banner "You can follow but not vote". No vote buttons.
- Secretary sees live tally and whether quorum is reached. Directors see their own vote; tally shown after close.
- Motion closes automatically at the close time (job). Result: Passed / Not passed / No quorum.
- A passed motion can create a linked plan change.
- Casting a vote needs the confirmation checkbox.

## Acceptance criteria
- [ ] Director sees "Your vote is needed" and can vote
- [ ] CEO calling the vote endpoint gets 403; audit event written
- [ ] Tally correct for every mix of For/Against/Abstain/not voted (table-driven test)
- [ ] Quorum counts votes cast including abstentions
- [ ] Motion closes at the exact close time in CTL's time zone (APP_TIMEZONE, default America/New_York)
- [ ] Changing a vote after close is rejected
- [ ] Passed motion links to its plan change; plan change links back
