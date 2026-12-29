"""Pytest suite for SynthForge guardrail repair loop, AST parser, and Groq stub."""

from __future__ import annotations

import pytest

from synthforge.ast_nodes import Expr, IteLe, Var
from synthforge.cegis import clamp_spec_z3
from synthforge.guardrail import (
    AstParseError,
    GroqGenerator,
    MockRepairGenerator,
    parse_ast_json,
    verify_with_repair,
)
from synthforge.verifier import verify_spec


class AlwaysBuggyGenerator:
    """Test generator that always proposes an unverified identity expression."""

    def propose(
        self,
        spec_desc: str,
        counterexamples: list[dict[str, int]],
        attempt: int,
    ) -> Expr:
        return Var("x")


def test_verify_with_repair_catches_counterexamples_and_verifies_clamp() -> None:
    """(a) Repair loop catches counterexamples and eventually verifies clamp."""
    result = verify_with_repair(
        generator=MockRepairGenerator(),
        spec_desc="clamp(x, low, high) within [low, high] when low <= high",
        var_names=["x", "low", "high"],
        spec_z3=clamp_spec_z3,
        max_attempts=5,
    )

    assert result.verified is True
    assert result.expr is not None
    assert len(result.history) >= 2
    assert verify_spec(result.expr, ["x", "low", "high"], clamp_spec_z3) is None
    assert result.expr.eval_py({"x": -10, "low": 0, "high": 5}) == 0
    assert result.expr.eval_py({"x": 3, "low": 0, "high": 5}) == 3
    assert result.expr.eval_py({"x": 12, "low": 0, "high": 5}) == 5


def test_verify_with_repair_exhausting_attempts_returns_unverified() -> None:
    """(b) Exhausting max_attempts returns verified=False without fabricating success."""
    result = verify_with_repair(
        generator=AlwaysBuggyGenerator(),
        spec_desc="clamp(x, low, high) within [low, high] when low <= high",
        var_names=["x", "low", "high"],
        spec_z3=clamp_spec_z3,
        max_attempts=3,
    )

    assert result.verified is False
    assert result.expr is None
    assert len(result.history) >= 1


def test_parse_ast_json_validates_and_rejects_bad_payloads() -> None:
    """AST JSON parser separates untrusted payloads from Z3 verification."""
    valid_json = (
        '{"op": "IteLe", "left": {"op": "Var", "name": "x"}, '
        '"right": {"op": "Var", "name": "low"}, '
        '"then_br": {"op": "Var", "name": "low"}, '
        '"else_br": {"op": "Var", "name": "x"}}'
    )
    expr = parse_ast_json(valid_json, allowed_vars={"x", "low", "high"})
    assert expr == IteLe(Var("x"), Var("low"), Var("low"), Var("x"))

    with pytest.raises(AstParseError):
        parse_ast_json("{not valid json")
    with pytest.raises(AstParseError):
        parse_ast_json({"op": "Var", "name": "evil"}, allowed_vars={"x", "low", "high"})
    with pytest.raises(AstParseError):
        parse_ast_json({"op": "Exec", "code": "os.system('rm -rf /')"})


def test_groq_generator_fails_loud_when_api_key_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """GroqGenerator raises RuntimeError when GROQ_API_KEY is unset."""
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    gen = GroqGenerator()
    with pytest.raises(RuntimeError, match="GROQ_API_KEY"):
        gen.propose("clamp", [], 0)
