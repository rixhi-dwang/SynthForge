"""Pytest suite for Phase 1 SynthForge vertical slice."""

from __future__ import annotations

import z3

from synthforge.ast_nodes import IteLe, Var
from synthforge.cegis import CLAMP_CANDIDATES, run_cegis
from synthforge.verifier import verify_spec


def clamp_spec_z3(env: dict[str, z3.ArithRef], out: z3.ArithRef) -> z3.BoolRef:
    """Formal specification for clamp(x, low, high) when low <= high."""
    x, low, high = env["x"], env["low"], env["high"]
    expected = z3.If(x < low, low, z3.If(x > high, high, x))
    return z3.Implies(
        low <= high,
        z3.And(out >= low, out <= high, out == expected),
    )


def test_buggy_candidate_fails_with_counterexample_outside_bounds() -> None:
    """(a) A buggy candidate fails verify_spec with x outside [low, high]."""
    # Only clamps the lower bound; fails when x > high.
    buggy_prog = IteLe(Var("x"), Var("low"), Var("low"), Var("x"))
    cex = verify_spec(buggy_prog, ["x", "low", "high"], clamp_spec_z3)

    assert cex is not None
    assert cex["low"] <= cex["high"]
    assert cex["x"] > cex["high"] or cex["x"] < cex["low"]
    # Verify the buggy output actually violates [low, high].
    out = buggy_prog.eval_py(cex)
    assert out < cex["low"] or out > cex["high"]


def test_run_cegis_rejects_buggy_and_verifies_clamp() -> None:
    """(b) run_cegis catches counterexamples on buggy candidates and verifies clamp."""
    verified_prog, history = run_cegis(
        CLAMP_CANDIDATES,
        ["x", "low", "high"],
        clamp_spec_z3,
    )

    assert len(history) >= 1
    # Re-verify the returned expression independently.
    assert verify_spec(verified_prog, ["x", "low", "high"], clamp_spec_z3) is None

    # Spot-check Python evaluation on representative inputs.
    assert verified_prog.eval_py({"x": -5, "low": 0, "high": 10}) == 0
    assert verified_prog.eval_py({"x": 4, "low": 0, "high": 10}) == 4
    assert verified_prog.eval_py({"x": 25, "low": 0, "high": 10}) == 10
