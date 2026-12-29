"""SMT-based formal verifier for SynthForge integer guardrail ASTs."""

from __future__ import annotations

from typing import Callable, Literal, NamedTuple

import z3

from synthforge.ast_nodes import Expr

SpecZ3 = Callable[[dict[str, z3.ArithRef], z3.ArithRef], z3.BoolRef]
VerificationStatus = Literal["unsat", "sat", "unknown"]


class InvalidSpecError(ValueError):
    """Raised when a specification or verification input is malformed."""


class VerificationUnknownError(RuntimeError):
    """Raised when Z3 returns 'unknown' (e.g., due to solver timeout)."""


class VerificationResult(NamedTuple):
    """Structured outcome from Z3 verification."""

    status: VerificationStatus
    counterexample: dict[str, int] | None
    reason: str | None = None


def verify_spec_detailed(
    prog: Expr,
    var_names: list[str],
    spec_z3: SpecZ3,
    timeout_ms: int = 2000,
) -> VerificationResult:
    """Verify `prog` against `spec_z3` and return a structured `VerificationResult`.

    Encodes: Exists vars, Not(spec_z3(z3_env, prog.to_z3(z3_env))).
    Distinguishes `unsat` (verified), `sat` (counterexample), and `unknown` (unverified).
    """
    if not isinstance(prog, Expr):
        raise InvalidSpecError(f"Expected Expr, got {type(prog).__name__}.")
    if not var_names or any(not isinstance(n, str) or not n.strip() for n in var_names):
        raise InvalidSpecError("var_names must be a non-empty list of variable names.")
    if len(set(var_names)) != len(var_names):
        raise InvalidSpecError(f"var_names contains duplicates: {var_names!r}")
    if timeout_ms <= 0:
        raise InvalidSpecError(f"timeout_ms must be positive, got {timeout_ms}.")

    solver = z3.Solver()
    solver.set("timeout", timeout_ms)

    z3_env: dict[str, z3.ArithRef] = {name: z3.Int(name) for name in var_names}
    prog_out = prog.to_z3(z3_env)

    try:
        spec_expr = spec_z3(z3_env, prog_out)
    except Exception as exc:
        raise InvalidSpecError(f"Specification raised an error: {exc}") from exc

    if not isinstance(spec_expr, z3.BoolRef):
        raise InvalidSpecError(
            f"spec_z3 must return a z3.BoolRef, got {type(spec_expr).__name__}."
        )

    # Search for an input assignment where the specification fails.
    solver.add(z3.Not(spec_expr))
    status = solver.check()

    if status == z3.unsat:
        return VerificationResult(status="unsat", counterexample=None)

    if status == z3.sat:
        model = solver.model()
        cex = {
            name: model.eval(z3_env[name], model_completion=True).as_long()
            for name in var_names
        }
        return VerificationResult(status="sat", counterexample=cex)

    return VerificationResult(
        status="unknown",
        counterexample=None,
        reason=solver.reason_unknown(),
    )


def verify_spec(
    prog: Expr,
    var_names: list[str],
    spec_z3: SpecZ3,
    timeout_ms: int = 2000,
) -> dict[str, int] | None:
    """Verify that `prog` satisfies `spec_z3` for all integer inputs.

    Returns:
        A concrete counterexample dict {var_name: int} if `sat`,
        or None if `unsat` (program is formally verified).
    Raises:
        VerificationUnknownError: If Z3 returns `unknown` or times out.
        InvalidSpecError: If the specification or program is malformed.
    """
    result = verify_spec_detailed(prog, var_names, spec_z3, timeout_ms=timeout_ms)
    if result.status == "unsat":
        return None
    if result.status == "sat":
        return result.counterexample
    raise VerificationUnknownError(
        f"Z3 verification returned 'unknown' (timeout_ms={timeout_ms}, reason={result.reason})"
    )
