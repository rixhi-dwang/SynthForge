"""Typer CLI walkthrough for SynthForge v0.1."""

from __future__ import annotations

import typer
import z3

from synthforge.cegis import CLAMP_CANDIDATES, CegisError, run_cegis
from synthforge.guardrail import MockRepairGenerator, verify_with_repair
from synthforge.pbe_strings import (
    STRING_CANDIDATES,
    find_ambiguity,
    synthesize_from_examples,
)
from synthforge.verifier import VerificationUnknownError

app = typer.Typer(
    help="SynthForge v0.1: Neuro-symbolic CEGIS, guardrail repair, and PBE CLI."
)


def _clamp_spec_z3(env: dict[str, z3.ArithRef], out: z3.ArithRef) -> z3.BoolRef:
    """Formal specification for clamp(x, low, high) when low <= high."""
    x, low, high = env["x"], env["low"], env["high"]
    expected = z3.If(x < low, low, z3.If(x > high, high, x))
    return z3.Implies(
        low <= high,
        z3.And(out >= low, out <= high, out == expected),
    )


@app.command("verify-clamp")
def verify_clamp(
    max_iters: int = typer.Option(20, help="Maximum CEGIS iterations."),
    timeout_ms: int = typer.Option(2000, help="Z3 solver timeout in milliseconds."),
    strict: bool = typer.Option(True, "--strict/--no-strict", help="Exit non-zero on failure."),
) -> None:
    """Run CEGIS over CLAMP_CANDIDATES and print counterexamples + verified AST."""
    try:
        expr, history = run_cegis(
            CLAMP_CANDIDATES,
            ["x", "low", "high"],
            _clamp_spec_z3,
            max_iters=max_iters,
            timeout_ms=timeout_ms,
        )
    except (CegisError, VerificationUnknownError) as exc:
        typer.echo(f"Verification failed: {exc}")
        if strict:
            raise typer.Exit(code=1) from exc
        return

    typer.echo(f"Counterexample history ({len(history)}): {history}")
    typer.echo(f"Verified expression: {expr}")


@app.command("repair-guardrail")
def repair_guardrail(
    max_attempts: int = typer.Option(5, help="Maximum propose-verify repair attempts."),
    timeout_ms: int = typer.Option(2000, help="Z3 solver timeout in milliseconds."),
    strict: bool = typer.Option(True, "--strict/--no-strict", help="Exit non-zero if unverified."),
) -> None:
    """Run the counterexample-guided guardrail repair loop with MockRepairGenerator."""
    result = verify_with_repair(
        generator=MockRepairGenerator(),
        spec_desc="clamp(x, low, high) within [low, high] when low <= high",
        var_names=["x", "low", "high"],
        spec_z3=_clamp_spec_z3,
        max_attempts=max_attempts,
        timeout_ms=timeout_ms,
    )

    typer.echo(f"Attempts/counterexamples ({len(result.history)}): {result.history}")
    typer.echo(f"Verified: {result.verified}")
    typer.echo(f"Expression: {result.expr}")

    if not result.verified and strict:
        raise typer.Exit(code=1)


@app.command("synth-string")
def synth_string(
    example: list[str] = typer.Option(
        ...,
        "--example",
        "-e",
        help="Input=output pair (e.g. '  Alice  =alice'). Repeatable.",
    ),
    probe: list[str] = typer.Option(
        [],
        "--probe",
        "-p",
        help="Optional probe input to check for candidate ambiguity.",
    ),
    strict: bool = typer.Option(
        False,
        "--strict/--no-strict",
        help="Exit non-zero if synthesis fails or ambiguity is detected.",
    ),
) -> None:
    """Synthesize a string-wrangling pipeline from examples and check probe ambiguity."""
    examples: list[tuple[str, str]] = []
    for item in example:
        inp, sep, out = item.partition("=")
        if not sep:
            typer.echo(f"Invalid --example {item!r}: expected 'input=output' format.")
            raise typer.Exit(code=2)
        examples.append((inp, out))

    prog = synthesize_from_examples(examples, STRING_CANDIDATES)
    ambiguity = find_ambiguity(examples, STRING_CANDIDATES, probe)

    if prog is None:
        typer.echo("Inferred pipeline: None (no consistent candidate found)")
        if strict:
            raise typer.Exit(code=1)
        return

    typer.echo(f"Inferred pipeline: {prog.describe()}")
    if ambiguity:
        typer.echo(f"Ambiguity detected: {ambiguity}")
        if strict:
            raise typer.Exit(code=1)
    elif probe:
        typer.echo("Ambiguity detected: None")


if __name__ == "__main__":
    app()
