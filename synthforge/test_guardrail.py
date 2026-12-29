"""Pytest suite for Phase 2A SynthForge guardrail repair loop."""

from __future__ import annotations

from synthforge.ast_nodes import Expr, Var
from synthforge.guardrail import MockRepairGenerator, verify_with_repair
from synthforge.test_demo import clamp_spec_z3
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
