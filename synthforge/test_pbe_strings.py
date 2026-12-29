"""Pytest suite for Phase 2B SynthForge string-wrangling PBE."""

from __future__ import annotations

from synthforge.pbe_strings import (
    STRING_CANDIDATES,
    find_ambiguity,
    synthesize_from_examples,
)


def test_synthesize_trim_and_lower_from_examples() -> None:
    """(a) Synthesize a trimming + lowercasing rule from 2-3 examples."""
    examples = [
        ("  Alice  ", "alice"),
        ("BOB", "bob"),
        ("  ChArLiE ", "charlie"),
    ]
    prog = synthesize_from_examples(examples, STRING_CANDIDATES)

    assert prog is not None
    assert prog.describe() == "Trim() |> Lower()"
    assert prog.eval_str("  SynthForge ") == "synthforge"


def test_find_ambiguity_surfaces_distinguishing_probe() -> None:
    """(b) Detect ambiguity when multiple programs fit initial examples."""
    # Both Trim() and Trim() |> Lower() (and others) fit this lowercase-only example.
    examples = [("  alice  ", "alice")]
    probes = ["  BOB  ", "  alice  "]

    ambiguity = find_ambiguity(examples, STRING_CANDIDATES, probes)

    assert ambiguity is not None
    assert "  BOB  " in ambiguity
    disagreements = ambiguity["  BOB  "]
    assert disagreements["Trim()"] == "BOB"
    assert disagreements["Trim() |> Lower()"] == "bob"
    # No disagreement on the already-seen lowercase probe.
    assert "  alice  " not in ambiguity


def test_synthesize_returns_none_on_contradictory_examples() -> None:
    """(c) Return None when examples contradict every candidate."""
    contradictory = [
        ("  abc  ", "abc"),
        ("  abc  ", "ABC"),
    ]
    assert synthesize_from_examples(contradictory, STRING_CANDIDATES) is None
