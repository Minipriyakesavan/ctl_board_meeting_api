"""assistant_service's grounding logic: citation extraction and the no-results fallback.
Uses FakeLLMClient (W0-05) so these never touch a real model.
"""

from app.ai.llm_client import FakeLLMClient
from app.repositories.document_repository import ChunkHit
from app.services.assistant_service import _build_context, _citations_used


def _hit(i: int) -> ChunkHit:
    return ChunkHit(
        document_id=i,
        filename=f"doc{i}.pdf",
        relative_path=f"folder/doc{i}.pdf",
        meeting="1st Board Meeting",
        page_number=i,
        content=f"Content of document {i}",
        rank=1.0,
    )


def test_citations_used_extracts_only_referenced_indices() -> None:
    hits = [_hit(1), _hit(2), _hit(3)]
    answer = "The board approved the budget [1]. See also [3]."
    citations = _citations_used(answer, hits)
    assert [c["citation_index"] for c in citations] == [1, 3]
    assert citations[0]["filename"] == "doc1.pdf"
    assert citations[1]["page_number"] == 3


def test_citations_used_ignores_out_of_range_indices() -> None:
    hits = [_hit(1)]
    citations = _citations_used("See [1] and [9].", hits)
    assert [c["citation_index"] for c in citations] == [1]


def test_build_context_includes_filename_meeting_and_page() -> None:
    context, included = _build_context([_hit(1)])
    assert included == 1
    assert "doc1.pdf" in context
    assert "1st Board Meeting" in context
    assert "page 1" in context


def test_build_context_stops_once_the_char_budget_is_spent() -> None:
    big_hits = [_hit(i) for i in range(1, 10)]
    for h in big_hits:
        h.content = "x" * 2000
    context, included = _build_context(big_hits)
    assert included < len(big_hits)
    assert len(context) < 9 * 2000


def test_fake_llm_client_records_messages_and_returns_configured_response() -> None:
    fake = FakeLLMClient(response="Carried 5-0.")
    result = fake.complete([{"role": "user", "content": "What was the vote?"}])
    assert result == "Carried 5-0."
    assert fake.calls == [[{"role": "user", "content": "What was the vote?"}]]
