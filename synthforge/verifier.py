"""SMT-based formal verifier for SynthForge integer guardrail ASTs."""

from __future__ import annotations

from typing import Callable

import z3

from synthforge.ast_nodes import Expr

SpecZ3 = Callable[[dict[str, z3.ArithRef], z3.ArithRef], z3.BoolRef]


class VerificationUnknownError(RuntimeError):
    """Raised when Z3 returns 'unknown' (e.g., due to solver timeout)."""


def verify_spec(
    prog: Expr,
    var_names: list[str],
    spec_z3: SpecZ3,
    timeout_ms: int = 2000,
) -> dict[str, int] | None:
    """Verify that `prog` satisfies `spec_z3` for all integer inputs.

    Encodes: Exists vars, Not(spec_z3(z3_env, prog.to_z3(z3_env))).
    Returns:
        A concrete counterexample dict {var_name: int} if `sat`,
        or None if `unsat` (program is formally verified).
    Raises:
        VerificationUnknownError: If Z3 returns `unknown` or times out.
    """
    solver = z3.Solver()
    solver.set("timeout", timeout_ms)

    z3_env: dict[str, z3.ArithRef] = {name: z3.Int(name) for name in var_names}
    prog_out = prog.to_z3(z3_env)

    # Searching for an input where the specification fails.
    solver.add(z3.Not(spec_z3(z3_env, prog_out)))
    status = solver.check()

    if status == z3.unsat:
        return None

    if status == z3.sat:
        model = solver.model()
        return {
            name: model.eval(z3_env[name], model_completion=True).as_long()
            for name in var_names
        }

    reason = solver.reason_unknown()
    raise VerificationUnknownError(
        f"Z3 verification returned 'unknown' (timeout_ms={timeout_ms}, reason={reason})"
    )
