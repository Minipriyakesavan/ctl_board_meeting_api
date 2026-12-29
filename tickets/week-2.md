# Week 2 — meetings, documents, import (23–27 Nov)
Specs: docs/spec/02-meetings-documents.md, docs/spec/08-import.md
Prerequisite: CTL has sent the document inventory or samples.

## W2-01 Meeting model and list (M)
Meetings table, statuses from the lifecycle, list page (upcoming first, then past), detail page shell. Role-filtered.
Done when: seeded Q3 and Q4 2026 meetings show for every persona with the right status pill.

## W2-02 File storage and upload (M)
MinIO client in repositories/, upload endpoint (type + size checks, SHA-256), versions table. Secretary-only.
Done when: allowed types upload; .exe and >100 MB rejected with plain messages; tests for each denied role.

## W2-03 Conversion and text extraction job (M)
RQ job: DOCX/PPTX/XLSX → PDF (LibreOffice headless), text extraction (pdfplumber), OCR fallback (Tesseract) for scans. Store page-level text.
Done when: a scanned PDF becomes searchable; OCR failure flags the file but keeps it viewable.

## W2-04 Document viewer (L)
PDF.js viewer: page thumbnails, zoom (default fit-width, large), keyboard paging, version picker. Source Serif 4 for any rendered text.
Done when: a 100-page PDF opens in under 3 s on staging; works at 768 px.

## W2-05 Full-text search index (S)
tsvector columns on page text, GIN index, search repository with permission filter.
Done when: search never returns a document the user can't open (test per role).

## W2-06 Import tool (L)
`make import MANIFEST=…`: reads manifest.csv, idempotent by hash, links to meeting/agenda item, writes reconciliation report (imported / flagged / rejected with reason).
Done when: running twice creates no duplicates; every row ends in exactly one state.

## W2-07 Trial import — one quarter (S)
Run on staging with CTL's real files for one quarter. Share report with the secretary. Real files never enter Git or CI.
Done when: the trial quarter reconciles 100%.
