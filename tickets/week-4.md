# Week 4 — annotations and search (7–11 Dec)
Spec: docs/spec/04-annotations.md

## W4-01 Annotation model (S)
Type (highlight/note/comment), page, text anchor (quote + offsets), visibility, author. Audit on create/share/delete.

## W4-02 Highlight and note in the viewer (L)
Select text → large toolbar (Highlight / Note / Comment). Anchors survive reload and zoom.
Done when: annotations render in the right place after reload at three zoom levels.

## W4-03 Private vs shared (M)
Default private. Toggle to shared with plain wording: "Only you can see this" / "The board can see this".
Done when: privacy test for each of the 9 other users via UI, API and search.

## W4-04 Comments and replies (M, replies cuttable)
Shared comments with replies; author edit/delete; in-app notification only.

## W4-05 Annotations panel (M)
Side list of annotations for the document, filter Mine / Shared, click to jump.

## W4-06 Search on Home (M)
One search box: documents + your private annotations + shared annotations. Results grouped and labelled, matched words highlighted.
Done when: a word in a private note is found only by its author.
