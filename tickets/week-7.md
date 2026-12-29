# Week 7 — minutes with AI (4–8 Jan)
Spec: docs/spec/06-minutes.md · Milestone M4

## W7-01 Minutes model and states (S)
Draft → in review → approved (read-only). Sections per agenda item: discussion, decisions, action items (owner, due date).

## W7-02 Source upload and transcription (M)
Upload notes (DOCX/PDF/text) or recording. faster-whisper job with progress. Split transcript by agenda item.

## W7-03 AI draft job (L)
Prompts in ai/prompts/minutes/. Per agenda item → JSON schema output with source span for every sentence. Retry on invalid JSON; flag sentences without a source. Progress shown.
Done when: 2-hour meeting drafts in under 3 minutes on CTL hardware.

## W7-04 Side-by-side editor (L)
Draft on the left, source on the right; click a sentence to see its source; unsupported sentences flagged amber. Manual writing works when the model is down.

## W7-05 Approval (M)
Secretary only; ConfirmCheckbox; minutes become read-only (edits return 409); emails all users.

## W7-06 Action items to Home (S)
Labels: "From the <meeting> meeting" before approval, "From the approved <meeting> minutes" after.

## W7-07 Evaluation run (M)
`make eval-minutes`: runs the 8-meeting set, reports captured / missed / invented decisions and actions. Tune prompts and chunking until ≥ 90%.
