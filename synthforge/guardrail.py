"""Neuro-symbolic guardrail repair loop and AST parsing/validation for SynthForge."""

from __future__ import annotations

import json
import os
from typing import Any, NamedTuple

from synthforge.ast_nodes import Add, AstError, Const, Expr, IteLe, Sub, Var
from synthforge.cegis import CandidateGenerator, cegis_synthesize
from synthforge.verifier import SpecZ3


class AstParseError(ValueError):
    """Raised when an LLM or external AST payload cannot be parsed or validated."""


class RepairResult(NamedTuple):
    """Structured result returned by `verify_with_repair`."""

    verified: bool
    expr: Expr | None
    history: list[dict[str, int]]


def parse_ast_json(
    payload: str | dict[str, Any],
    allowed_vars: set[str] | None = None,
) -> Expr:
    """Parse and validate a JSON string or dict into a typed SynthForge `Expr`.

    Separates untrusted candidate text parsing/validation from AST construction
    and Z3 verification.
    """
    if isinstance(payload, str):
        try:
            data = json.loads(payload)
        except json.JSONDecodeError as exc:
            raise AstParseError(f"Invalid JSON AST payload: {exc}") from exc
    elif isinstance(payload, dict):
        data = payload
    else:
        raise AstParseError(f"AST payload must be str or dict, got {type(payload).__name__}.")

    return _build_ast_node(data, allowed_vars)


def _build_ast_node(
    node: Any,
    allowed_vars: set[str] | None,
) -> Expr:
    if not isinstance(node, dict):
        raise AstParseError(f"AST node must be a dict, got {type(node).__name__}.")

    op = node.get("op")
    try:
        if op == "Var":
            name = node.get("name")
            if allowed_vars is not None and name not in allowed_vars:
                raise AstParseError(f"Variable {name!r} is not in allowed_vars={sorted(allowed_vars)}.")
            return Var(name=name)  # type: ignore[arg-type]

        if op == "Const":
            return Const(value=node.get("value"))  # type: ignore[arg-type]

        if op == "Add":
            return Add(
                left=_build_ast_node(node.get("left"), allowed_vars),
                right=_build_ast_node(node.get("right"), allowed_vars),
            )

        if op == "Sub":
            return Sub(
                left=_build_ast_node(node.get("left"), allowed_vars),
                right=_build_ast_node(node.get("right"), allowed_vars),
            )

        if op == "IteLe":
            return IteLe(
                left=_build_ast_node(node.get("left"), allowed_vars),
                right=_build_ast_node(node.get("right"), allowed_vars),
                then_br=_build_ast_node(node.get("then_br"), allowed_vars),
                else_br=_build_ast_node(node.get("else_br"), allowed_vars),
            )
    except AstError as exc:
        raise AstParseError(f"Invalid AST node {op!r}: {exc}") from exc

    raise AstParseError(f"Unsupported or missing AST op: {op!r}.")


class MockRepairGenerator:
    """Offline, deterministic MOCK generator for `clamp(x, low, high)` repair.

    This is a heuristic mock used for offline testing and demos—not a live LLM.
    """

    def propose(
        self,
        spec_desc: str,
        counterexamples: list[dict[str, int]],
        attempt: int,
    ) -> Expr:
        if not counterexamples:
            # Attempt 0: naive identity expression (violates both bounds).
            return Var("x")

        saw_below_low = any(cex["x"] < cex["low"] for cex in counterexamples)
        saw_above_high = any(cex["x"] > cex["high"] for cex in counterexamples)

        if saw_below_low and saw_above_high:
            return IteLe(
                Var("x"),
                Var("low"),
                Var("low"),
                IteLe(Var("high"), Var("x"), Var("high"), Var("x")),
            )
        if saw_below_low:
            return IteLe(Var("x"), Var("low"), Var("low"), Var("x"))
        return IteLe(Var("high"), Var("x"), Var("high"), Var("x"))


class GroqGenerator:
    """Optional Groq LLM generator stub (requires GROQ_API_KEY; live API not yet wired)."""

    SYSTEM_PROMPT = (
        "You are a neuro-symbolic program synthesizer. Return only a valid "
        "JSON AST using ops: Var, Const, Add, Sub, and IteLe."
    )
    USER_TEMPLATE = (
        "Specification: {spec_desc}\n"
        "Attempt: {attempt}\n"
        "Counterexamples to fix: {counterexamples}\n"
        "Propose a repaired expression."
    )

    def __init__(self, model: str = "llama-3.3-70b-versatile") -> None:
        self.model = model

    def format_messages(
        self,
        spec_desc: str,
        counterexamples: list[dict[str, int]],
        attempt: int,
    ) -> list[dict[str, str]]:
        """Format system/user prompt messages for the LLM call."""
        return [
            {"role": "system", "content": self.SYSTEM_PROMPT},
            {
                "role": "user",
                "content": self.USER_TEMPLATE.format(
                    spec_desc=spec_desc,
                    attempt=attempt,
                    counterexamples=counterexamples,
                ),
            },
        ]

    def propose(
        self,
        spec_desc: str,
        counterexamples: list[dict[str, int]],
        attempt: int,
    ) -> Expr:
        api_key = os.getenv("GROQ_API_KEY")
        if not api_key:
            raise RuntimeError(
                "GROQ_API_KEY environment variable is not set; cannot call GroqGenerator."
            )
        _ = self.format_messages(spec_desc, counterexamples, attempt)
        raise NotImplementedError(
            "Live Groq HTTP/SDK integration is not implemented yet; "
            "use MockRepairGenerator for offline runs."
        )


def verify_with_repair(
    generator: CandidateGenerator,
    spec_desc: str,
    var_names: list[str],
    spec_z3: SpecZ3,
    max_attempts: int = 5,
    timeout_ms: int = 2000,
) -> RepairResult:
    """Iteratively propose, verify, and repair candidate expressions via CEGIS + Z3.

    Never marks an unverified expression as passed: returns `verified=False` and
    `expr=None` if `max_attempts` is exhausted or Z3 returns `unknown`.
    """
    result = cegis_synthesize(
        generator=generator,
        spec_desc=spec_desc,
        var_names=var_names,
        spec_z3=spec_z3,
        max_iters=max_attempts,
        timeout_ms=timeout_ms,
    )
    return RepairResult(
        verified=result.verified,
        expr=result.expr,
        history=result.history,
    )
