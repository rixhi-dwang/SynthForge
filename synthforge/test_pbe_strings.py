"""Pytest suite for SynthForge string-wrangling PBE and ambiguity detection."""

from __future__ import annotations

import pytest

from synthforge.pbe_strings import (
    STRING_CANDIDATES,
    PbeValidationError,
    Pipe,
    Replace,
    Slice,
    SplitPart,
    Trim,
    Upper,
    enumerate_string_candidates,
    find_ambiguity,
    synthesize_from_examples,
    synthesize_pbe,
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
    examples = [("  alice  ", "alice")]
    probes = ["  BOB  ", "  alice  "]

    ambiguity = find_ambiguity(examples, STRING_CANDIDATES, probes)

    assert ambiguity is not None
    assert "  BOB  " in ambiguity
    disagreements = ambiguity["  BOB  "]
    assert disagreements["Trim()"] == "BOB"
    assert disagreements["Trim() |> Lower()"] == "bob"
    assert "  alice  " not in ambiguity


def test_synthesize_returns_none_on_contradictory_examples() -> None:
    """(c) Return None when examples contradict every candidate."""
    contradictory = [
        ("  abc  ", "abc"),
        ("  abc  ", "ABC"),
    ]
    assert synthesize_from_examples(contradictory, STRING_CANDIDATES) is None


def test_synthesize_pbe_distinguishes_ambiguous_vs_unique_in_dsl() -> None:
    """synthesize_pbe refuses to guess when multiple DSL candidates match."""
    ambiguous = synthesize_pbe(
        [("  alice  ", "alice")],
        STRING_CANDIDATES,
        probe_inputs=["  BOB  "],
    )
    assert ambiguous.status == "ambiguous"
    assert ambiguous.program is None
    assert len(ambiguous.matching_programs) > 1
    assert ambiguous.ambiguity is not None

    unique = synthesize_pbe(
        [("  Alice@Example.COM ", "alice")],
        STRING_CANDIDATES,
    )
    assert unique.status == "unique_in_dsl"
    assert unique.program is not None
    assert unique.program.describe() == "Trim() |> SplitPart('@', 0) |> Lower()"


def test_pbe_ops_and_validation_errors() -> None:
    """DSL operations handle edge cases and reject invalid parameters."""
    pipe = Pipe((Trim(), Replace("_", "-"), Upper(), Slice(0, 5)))
    assert pipe.eval_str("  ab_cd_ef  ") == "AB-CD"
    assert SplitPart("@", 5).apply("only_one_part") == ""

    with pytest.raises(PbeValidationError):
        SplitPart("", 0)
    with pytest.raises(PbeValidationError):
        Replace("", "x")
    with pytest.raises(PbeValidationError):
        synthesize_pbe([], enumerate_string_candidates())
