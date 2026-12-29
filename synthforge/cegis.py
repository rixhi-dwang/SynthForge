"""Counterexample-Guided Inductive Synthesis (CEGIS) engine for SynthForge."""

from __future__ import annotations

from typing import Iterable, NamedTuple, Protocol

import z3

from synthforge.ast_nodes import Expr, IteLe, Var
from synthforge.verifier import (
    InvalidSpecError,
    SpecZ3,
    VerificationUnknownError,
    verify_spec_detailed,
)


class CegisError(RuntimeError):
    """Raised when CEGIS fails to find a verified program within budget."""


class CandidateExhaustedError(CegisError):
    """Raised when a finite candidate pool has no remaining consistent candidates."""


class CandidateGenerator(Protocol):
    """Protocol for pluggable candidate generators (symbolic, heuristic, or LLM-backed)."""

    def propose(
        self,
        spec_desc: str,
        counterexamples: list[dict[str, int]],
        attempt: int,
    ) -> Expr:
        """Propose a candidate `Expr` given the spec description and prior counterexamples."""


class CegisResult(NamedTuple):
    """Structured outcome from a CEGIS synthesis/verification run."""

    verified: bool
    expr: Expr | None
    history: list[dict[str, int]]
    attempts: int
    reason: str | None = None


def clamp_spec_z3(env: dict[str, z3.ArithRef], out: z3.ArithRef) -> z3.BoolRef:
    """Formal specification for clamp(x, low, high) when low <= high."""
    x, low, high = env["x"], env["low"], env["high"]
    expected = z3.If(x < low, low, z3.If(x > high, high, x))
    return z3.Implies(
        low <= high,
        z3.And(out >= low, out <= high, out == expected),
    )


def _passes_example(prog: Expr, cex: dict[str, int], spec_z3: SpecZ3) -> bool:
    """Check whether `prog` satisfies `spec_z3` on a single concrete example."""
    out_val = prog.eval_py(cex)
    concrete_env: dict[str, z3.ArithRef] = {
        name: z3.IntVal(val) for name, val in cex.items()
    }
    solver = z3.Solver()
    solver.add(spec_z3(concrete_env, z3.IntVal(out_val)))
    return solver.check() == z3.sat


class CandidatePoolGenerator:
    """Adapts a finite iterable of `Expr` candidates into a `CandidateGenerator`."""

    def __init__(self, candidates: Iterable[Expr], spec_z3: SpecZ3) -> None:
        self._pool = list(candidates)
        self._spec_z3 = spec_z3

    def propose(
        self,
        spec_desc: str,
        counterexamples: list[dict[str, int]],
        attempt: int,
    ) -> Expr:
        for idx, cand in enumerate(self._pool):
            if all(_passes_example(cand, cex, self._spec_z3) for cex in counterexamples):
                self._pool = self._pool[idx + 1 :]
                return cand
        raise CandidateExhaustedError(
            "No remaining candidates satisfy accumulated counterexamples."
        )


def cegis_synthesize(
    generator: CandidateGenerator,
    spec_desc: str,
    var_names: list[str],
    spec_z3: SpecZ3,
    max_iters: int = 20,
    timeout_ms: int = 2000,
) -> CegisResult:
    """Run the core CEGIS loop: Generate -> Verify (Z3) -> Counterexample -> Refine.

    Never marks a candidate as verified when Z3 returns `sat` or `unknown`.
    """
    if max_iters <= 0:
        raise ValueError(f"max_iters must be positive, got {max_iters}.")

    history: list[dict[str, int]] = []
    seen_cex: set[tuple[tuple[str, int], ...]] = set()

    for attempt in range(max_iters):
        try:
            candidate = generator.propose(spec_desc, list(history), attempt)
        except CandidateExhaustedError as exc:
            return CegisResult(
                verified=False,
                expr=None,
                history=history,
                attempts=attempt,
                reason=str(exc),
            )

        try:
            verdict = verify_spec_detailed(
                candidate, var_names, spec_z3, timeout_ms=timeout_ms
            )
        except InvalidSpecError:
            raise

        if verdict.status == "unsat":
            return CegisResult(
                verified=True,
                expr=candidate,
                history=history,
                attempts=attempt + 1,
            )

        if verdict.status == "unknown":
            return CegisResult(
                verified=False,
                expr=None,
                history=history,
                attempts=attempt + 1,
                reason=f"Z3 returned unknown (timeout_ms={timeout_ms}, reason={verdict.reason})",
            )

        # verdict.status == "sat": extract and cache counterexample for next iteration.
        if verdict.counterexample is not None:
            key = tuple((name, verdict.counterexample[name]) for name in var_names)
            if key not in seen_cex:
                seen_cex.add(key)
                history.append(verdict.counterexample)

    return CegisResult(
        verified=False,
        expr=None,
        history=history,
        attempts=max_iters,
        reason=f"CEGIS exceeded max_iters={max_iters} without a verified candidate.",
    )


def run_cegis(
    candidates: Iterable[Expr],
    var_names: list[str],
    spec_z3: SpecZ3,
    max_iters: int = 20,
    timeout_ms: int = 2000,
) -> tuple[Expr, list[dict[str, int]]]:
    """Run CEGIS over a finite candidate list and return `(verified_expr, history)`.

    Raises:
        VerificationUnknownError: If Z3 returns `unknown` or times out.
        CegisError: If no candidate is verified within `max_iters`.
    """
    generator = CandidatePoolGenerator(candidates, spec_z3)
    result = cegis_synthesize(
        generator=generator,
        spec_desc="finite candidate pool",
        var_names=var_names,
        spec_z3=spec_z3,
        max_iters=max_iters,
        timeout_ms=timeout_ms,
    )
    if result.verified and result.expr is not None:
        return result.expr, result.history
    if result.reason and result.reason.startswith("Z3 returned unknown"):
        raise VerificationUnknownError(result.reason)
    raise CegisError(result.reason or "CEGIS failed to verify any candidate.")


# Deterministic candidate list for clamp(x, low, high).
# Intentionally places buggy candidates first so CEGIS must catch counterexamples.
CLAMP_CANDIDATES: list[Expr] = [
    # 1. Identity: fails when x < low or x > high.
    Var("x"),
    # 2. Constant low: fails when low < x <= high.
    Var("low"),
    # 3. Lower-bound clamp only: fails when x > high.
    IteLe(Var("x"), Var("low"), Var("low"), Var("x")),
    # 4. Upper-bound clamp only: fails when x < low.
    IteLe(Var("high"), Var("x"), Var("high"), Var("x")),
    # 5. Correct clamp(x, low, high): x <= low ? low : (high <= x ? high : x).
    IteLe(
        Var("x"),
        Var("low"),
        Var("low"),
        IteLe(Var("high"), Var("x"), Var("high"), Var("x")),
    ),
]
