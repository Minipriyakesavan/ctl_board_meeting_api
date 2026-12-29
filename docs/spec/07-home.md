# Home

## Rules
- Shows: next meeting, what needs your attention (persona-specific), action items, search.
- Status tiles: four tiles that sum to the total, plus a separate "Plan changed" tile.
- Copy differs by persona (see 00-overview.md).

## Acceptance criteria
- [ ] Director with an open motion sees "Your vote is needed" first
- [ ] CEO sees "You can follow but not vote" for open motions
- [ ] The four status tiles always sum to the total (property test)
- [ ] Action item source label matches minutes state

## CR-01 additions (behind `FEATURE_BOARD_CYCLE`)
Extra "needs your attention" items:
- Executive with a report due: "Your Q4 2026 report is due on 22 October" (amber when overdue)
- Executive with a returned report: "Your report was returned: <reason>"
- CEO/COO: "3 of 4 reports received for Q4 2026 — consolidate and send to the chair"
- Chair: "Reports received from the CEO" and "Publish the Q4 agenda by 29 October"
- Secretary on the meeting day: "Take notes for today's meeting"

### Acceptance criteria (CR-01)
- [ ] Each item appears only for its role and disappears when done
- [ ] Existing persona messages ("Your vote is needed", "You can follow but not vote") unchanged
