# Import of one year of documents

## Steps
1. Inventory: list every file → `import/manifest.csv` (path, meeting date, type, agenda item, notes).
2. Secretary reviews the manifest.
3. `make import MANIFEST=import/manifest.csv` — stores original, extracts text/OCR, indexes, links to meeting. Idempotent by SHA-256.
4. Past minutes imported as approved and read-only.
5. Past action items extracted by AI, confirmed by the secretary before appearing on Home.
6. Reconciliation report: in / imported / flagged / rejected, with reasons.

## Acceptance criteria
- [ ] Running the import twice creates no duplicates
- [ ] Every manifest row ends in exactly one of: imported, flagged, rejected
- [ ] Failed OCR still keeps the original viewable and flags it
- [ ] Real CTL documents never committed to the repository or used in CI
