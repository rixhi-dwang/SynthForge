"""Counterexample-Guided Inductive Synthesis (CEGIS) loop for SynthForge."""

from __future__ import annotations

from typing import Iterable

import z3

from synthforge.ast_nodes import Expr, IteLe, Var
from synthforge.verifier import SpecZ3, verify_spec


class CegisError(RuntimeError):
    """Raised when CEGIS fails to find a verified program within budget."""


def _passes_example(prog: Expr, cex: dict[str, int], spec_z3: SpecZ3) -> bool:
    """Check whether `prog` satisfies `spec_z3` on a single concrete example."""
    out_val = prog.eval_py(cex)
    concrete_env: dict[str, z3.ArithRef] = {
        name: z3.IntVal(val) for name, val in cex.items()
    }
    solver = z3.Solver()
    solver.add(spec_z3(concrete_env, z3.IntVal(out_val)))
    return solver.check() == z3.sat


def run_cegis(
    candidates: Iterable[Expr],
    var_names: list[str],
    spec_z3: SpecZ3,
    max_iters: int = 20,
    timeout_ms: int = 2000,
) -> tuple[Expr, list[dict[str, int]]]:
    """Run the CEGIS loop over `candidates` against `spec_z3`.

    Caches seen counterexamples, filters candidates using `eval_py` on accumulated
    examples before invoking the Z3 verifier, and returns `(verified_expr, history)`.
    """
    counterexample_history: list[dict[str, int]] = []
    seen_cex: set[tuple[tuple[str, int], ...]] = set()
    candidate_pool = list(candidates)

    for _ in range(max_iters):
        # 1. Inductive filter: pick first candidate consistent with all seen examples.
        chosen: Expr | None = None
        remaining: list[Expr] = []
        for idx, cand in enumerate(candidate_pool):
            if all(_passes_example(cand, cex, spec_z3) for cex in counterexample_history):
                chosen = cand
                remaining = candidate_pool[idx + 1 :]
                break

        if chosen is None:
            raise CegisError("No remaining candidates satisfy accumulated counterexamples.")

        # 2. Formal verification via Z3.
        cex = verify_spec(chosen, var_names, spec_z3, timeout_ms=timeout_ms)
        if cex is None:
            return chosen, counterexample_history

        # 3. Record new counterexample and prune the failed candidate.
        key = tuple((name, cex[name]) for name in var_names)
        if key not in seen_cex:
            seen_cex.add(key)
            counterexample_history.append(cex)
        candidate_pool = remaining

    raise CegisError(f"CEGIS exceeded max_iters={max_iters} without a verified candidate.")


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
