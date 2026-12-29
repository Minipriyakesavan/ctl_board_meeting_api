# Minutes

## Rules
- Secretary uploads notes (DOCX/PDF/text) or a recording (transcribed by faster-whisper).
- AI (Gemma 4) drafts minutes per agenda item: discussion summary, decisions, action items (owner, due date).
- Every AI sentence links back to its source passage. Unsupported sentences are flagged.
- Secretary edits side by side with the source, then approves (confirmation checkbox).
- On approval: minutes become read-only; action items appear on Home with "From the approved <meeting> minutes".
- Before approval, action items show "From the <meeting> meeting".

## AI quality gate
- Evaluation set: 8 past CTL meetings (notes + real approved minutes).
- Score: share of real decisions and action items captured, minus invented ones. Must be ≥ 90% before UAT.

## Acceptance criteria
- [ ] Draft generated as a background job with progress shown
- [ ] 2-hour transcript drafted in under 3 minutes on CTL hardware
- [ ] Only the secretary sees the approve button; API enforces it
- [ ] After approval, edit attempts return 409
- [ ] Action item labels change on approval
- [ ] If the model is unavailable, the secretary can write minutes manually

## CR-01 additions (behind `FEATURE_BOARD_CYCLE`)
The secretary takes notes while the meeting is in progress. Uploading notes or a recording afterwards still works.

### Live notes
- From the meeting page, on the meeting day, the secretary selects "Take notes". The screen shows the published agenda, one section per item, in order.
- Per item: a large text box for discussion notes, plus quick buttons "Add decision" and "Add action item" (owner from the user list, due date).
- Attendance at the top: tick who is present; quorum shown.
- Saves automatically every 10 seconds and when moving between items. Shows "Saved at 10:42". If the connection drops: "Not saved — you are offline. Keep typing; we will save when you are back online." (kept in the browser until saved)
- Works with the AI switched off. No AI runs during the meeting.
- Only the secretary can open it. Everyone else gets 404.
- Every save carries the version it was based on. If the stored version is newer (for example the same notes open on two devices), the save is refused (409) and the screen says "These notes were changed on another device. Reload to see the latest version — your text is kept below." Nothing is overwritten silently.
- The browser buffer for unsaved notes is cleared on sign-out and on idle sign-out.
- "End meeting" (confirmation checkbox) sets the meeting to held and locks the live notes.
- The chair can undo "End meeting" (confirmation checkbox) until a minutes draft exists. The notes reopen for the secretary.

### Audit
- Not audited: autosaves (too many, no meaning on their own).
- Audited: opening the notes, adding or removing a decision or action item, attendance changes, "End meeting" and undoing it ("Priya Shah ended the Q4 2026 meeting at 11:52").

### From live notes to minutes
- The live notes become the source for the AI draft (same rules as above: every sentence links to its source, unsupported ones flagged). The secretary can also skip the AI and turn the notes straight into minutes.
- Decisions and action items typed live are carried over as they are; the AI does not rewrite them.

### Minutes into the next meeting's pack
Two models; the one in force depends on CTL's answer (00-overview open questions). Build model A until answered.

**Model A — secretary approves (default, release 1 behaviour)**
- When minutes are approved, the approved minutes PDF is added to the next meeting as a linked paper under the item "Minutes of the previous meeting" (created if missing).

**Model B — board confirms at the next meeting (if CTL confirms)**
- The secretary marks the minutes "Ready for the board" (confirmation checkbox). The draft PDF is added to the next meeting under a decision item "Confirm the minutes of the Q3 2026 meeting".
- Confirmation reuses the existing motion machinery (spec 05): a motion linked to the item, same quorum and tally rules. No separate approval code.
- Motion passes → minutes become approved and read-only (as today); action-item labels change.
- Motion not passed or no quorum → minutes reopen for the secretary with the board's requested corrections, and go to the following meeting again. Every reopen and resubmit is audited.
- Action items: between the meeting and the confirmation they show on Home as "Proposed in the Q3 2026 meeting" (TODO: CTL to confirm this is acceptable; the gap can be a full quarter).

**Both models**
- If the next meeting does not exist yet, the minutes are added when it is created.
- If the next meeting's agenda is already published, adding the minutes creates a new agenda version and sends the "agenda updated" email (spec 03, republishing). It is never silent.
- Adding is idempotent: retries never add the minutes twice.

### Acceptance criteria (CR-01)
- [ ] Secretary takes notes on all Q4 items; reload loses nothing
- [ ] Offline typing is saved when the connection returns
- [ ] Any other role requesting live notes gets 404 (test all 9)
- [ ] After "End meeting", edits to live notes return 409
- [ ] AI draft uses the live notes as its source; manual path works with the model down
- [ ] Approving Q3 minutes adds them to the Q4 meeting under "Minutes of the previous meeting" exactly once
- [ ] If the Q4 agenda is already published, a new agenda version is created and all users get one "agenda updated" email
- [ ] A stale save returns 409 and the typed text is kept on screen
- [ ] Signing out clears the browser buffer
- [ ] Chair can undo "End meeting" until a draft exists; afterwards the API returns 409
- [ ] Audit has entries for open, decision/action changes, attendance, end and undo — and none for autosaves
- [ ] With the flag off, the minutes flow is exactly as before
