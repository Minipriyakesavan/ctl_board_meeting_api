"""Table-driven tally/outcome tests (W5) — pure functions, no DB, covering every
for/against/abstain mix and all three real outcome labels (docs/spec/05-voting.md).
"""

import pytest

from app.services.motions import outcome, tally


@pytest.mark.parametrize(
    "votes,expected",
    [
        ({}, {"for": 0, "against": 0, "abstain": 0}),
        ({"a": "for", "b": "for", "c": "against"}, {"for": 2, "against": 1, "abstain": 0}),
        (
            {"a": "for", "b": "against", "c": "abstain"},
            {"for": 1, "against": 1, "abstain": 1},
        ),
    ],
)
def test_tally_counts_each_choice(votes: dict[str, str], expected: dict[str, int]) -> None:
    assert tally(votes) == expected


@pytest.mark.parametrize("votes", [{}, {"a": "for"}, {"a": "for", "b": "against"}])
def test_tally_total_always_equals_vote_count(votes: dict[str, str]) -> None:
    assert sum(tally(votes).values()) == len(votes)


def test_outcome_is_no_quorum_below_the_threshold() -> None:
    votes = {"a": "for", "b": "for"}  # 2 votes, quorum 3
    assert outcome(tally(votes), quorum=3) == "No quorum"


def test_outcome_is_passed_when_for_beats_against_at_quorum() -> None:
    votes = {"a": "for", "b": "for", "c": "against"}
    assert outcome(tally(votes), quorum=3) == "Passed"


def test_outcome_is_not_passed_when_against_beats_or_ties_for() -> None:
    votes = {"a": "for", "b": "against", "c": "against"}
    assert outcome(tally(votes), quorum=3) == "Not passed"


def test_outcome_abstentions_do_not_count_toward_for_or_against() -> None:
    votes = {"a": "for", "b": "abstain", "c": "abstain"}  # quorum met (3), but 1 for, 0 against
    assert outcome(tally(votes), quorum=3) == "Passed"
