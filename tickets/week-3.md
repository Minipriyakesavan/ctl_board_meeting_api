# Week 3 — agenda creation (30 Nov – 4 Dec)
Spec: docs/spec/03-agenda.md · Milestone M2

## W3-01 Agenda data model (S)
Agenda + items (title, presenter, minutes, type, order, linked documents). Draft/published state. Audit on every change.

## W3-02 Draft privacy (S)
Only chair and secretary can read drafts. Everyone else gets 404. Includes linked documents and search.
Done when: permission matrix test covers all 10 personas.

## W3-03 Agenda editor (L)
Add/edit/delete items, attach papers from the meeting, type selector. Matches the mockup's editor screen.
Done when: secretary creates all Q4 items without touching the keyboard shortcut list.

## W3-04 Reorder and time tracking (M)
Drag to reorder (dnd-kit) plus Move up / Move down buttons. Start times recalculate; running total vs meeting length; over-time warning in amber.
Done when: reorder updates every start time; keyboard-only reorder works.

## W3-05 Suggest agenda — rules (M)
Suggestions from open action items, plan changes since last meeting, standing items. Each shows its reason. Nothing added without a click.
Done when: every open Q3 action appears as a suggestion.

## W3-06 Suggest agenda — AI ranking (S, cuttable)
Gemma 4 via llm_client ranks and words suggestions; falls back to rule order if the model is unavailable.

## W3-07 Publish with confirmation (M)
ConfirmCheckbox gates the button; API requires confirmed: true; publish emails all users (queued job; Mailpit in dev).
Done when: Playwright journey "secretary builds and publishes Q4 agenda" passes.
