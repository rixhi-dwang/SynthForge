"""Pytest suite for SynthForge AST, Z3 verifier, and CEGIS core."""

from __future__ import annotations

import pytest
import z3

from synthforge.ast_nodes import Add, AstError, Const, IteLe, Sub, Var
from synthforge.cegis import (
    CLAMP_CANDIDATES,
    CegisError,
    cegis_synthesize,
    clamp_spec_z3,
    run_cegis,
)
from synthforge.verifier import (
    InvalidSpecError,
    VerificationUnknownError,
    verify_spec,
    verify_spec_detailed,
)


def test_ast_eval_and_z3_compilation() -> None:
    """AST nodes evaluate consistently in Python and Z3."""
    expr = Add(Sub(Var("x"), Const(2)), IteLe(Var("x"), Const(5), Const(10), Const(0)))
    assert expr.eval_py({"x": 4}) == (4 - 2) + 10
    assert expr.eval_py({"x": 6}) == (6 - 2) + 0

    z3_x = z3.Int("x")
    solver = z3.Solver()
    solver.add(z3_x == 4, expr.to_z3({"x": z3_x}) == 12)
    assert solver.check() == z3.sat


def test_ast_validation_rejects_invalid_inputs() -> None:
    """AST rejects booleans-as-ints, empty var names, missing env vars, and bad children."""
    with pytest.raises(AstError):
        Const(True)  # type: ignore[arg-type]
    with pytest.raises(AstError):
        Var("")
    with pytest.raises(AstError):
        Add(Var("x"), "not-an-expr")  # type: ignore[arg-type]
    with pytest.raises(KeyError):
        Var("missing").eval_py({"x": 1})


def test_verifier_rejects_invalid_specs() -> None:
    """Verifier raises InvalidSpecError on malformed var_names or non-BoolRef specs."""
    with pytest.raises(InvalidSpecError):
        verify_spec(Var("x"), [], clamp_spec_z3)
    with pytest.raises(InvalidSpecError):
        verify_spec(Var("x"), ["x", "x"], clamp_spec_z3)
    with pytest.raises(InvalidSpecError):
        verify_spec(Var("x"), ["x"], lambda env, out: True)  # type: ignore[arg-type, return-value]


def test_verifier_handles_unknown_without_claiming_verified(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """UNKNOWN solver outcome is never treated as UNSAT/verified."""
    monkeypatch.setattr(z3.Solver, "check", lambda self: z3.unknown)
    monkeypatch.setattr(z3.Solver, "reason_unknown", lambda self: "timeout")

    detailed = verify_spec_detailed(Var("x"), ["x", "low", "high"], clamp_spec_z3)
    assert detailed.status == "unknown"
    assert detailed.counterexample is None

    with pytest.raises(VerificationUnknownError):
        verify_spec(Var("x"), ["x", "low", "high"], clamp_spec_z3)

    cegis_res = cegis_synthesize(
        generator=_SingleExprGenerator(Var("x")),
        spec_desc="clamp",
        var_names=["x", "low", "high"],
        spec_z3=clamp_spec_z3,
        max_iters=2,
    )
    assert cegis_res.verified is False
    assert cegis_res.expr is None


class _SingleExprGenerator:
    def __init__(self, expr: Var) -> None:
        self._expr = expr

    def propose(self, spec_desc: str, counterexamples: list[dict[str, int]], attempt: int) -> Var:
        return self._expr


def test_buggy_candidate_fails_with_counterexample_outside_bounds() -> None:
    """(a) A buggy candidate fails verify_spec with x outside [low, high]."""
    buggy_prog = IteLe(Var("x"), Var("low"), Var("low"), Var("x"))
    cex = verify_spec(buggy_prog, ["x", "low", "high"], clamp_spec_z3)

    assert cex is not None
    assert cex["low"] <= cex["high"]
    assert cex["x"] > cex["high"] or cex["x"] < cex["low"]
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
    assert verify_spec(verified_prog, ["x", "low", "high"], clamp_spec_z3) is None
    assert verified_prog.eval_py({"x": -5, "low": 0, "high": 10}) == 0
    assert verified_prog.eval_py({"x": 4, "low": 0, "high": 10}) == 4
    assert verified_prog.eval_py({"x": 25, "low": 0, "high": 10}) == 10


def test_run_cegis_raises_when_all_candidates_fail() -> None:
    """run_cegis raises CegisError when no candidate satisfies the spec."""
    with pytest.raises(CegisError):
        run_cegis([Var("x"), Var("low")], ["x", "low", "high"], clamp_spec_z3)
