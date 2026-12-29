# Annotations

## Rules
- Tools: highlight, note, comment. Anchored to page + text range.
- Visibility: private (default) or shared with the board. Can be changed by the author.
- Shared comments support replies. Author can edit or delete their own.
- Search on Home covers documents + your own private annotations + shared annotations.

## Acceptance criteria
- [ ] Highlight survives reload and appears in the right place
- [ ] Private note never visible to any other user — via UI, API, or search (test all 9 others)
- [ ] Switching to shared notifies nobody by email (in-app only)
- [ ] Search for a word in a private note returns it only for its author
