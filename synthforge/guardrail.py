"""Neuro-symbolic guardrail repair loop for SynthForge."""

from __future__ import annotations

import os
from typing import NamedTuple, Protocol

from synthforge.ast_nodes import Expr, IteLe, Var
from synthforge.verifier import SpecZ3, verify_spec


class RepairResult(NamedTuple):
    """Structured result returned by `verify_with_repair`."""

    verified: bool
    expr: Expr | None
    history: list[dict[str, int]]


class CandidateGenerator(Protocol):
    """Protocol for proposing candidate AST expressions from specs and counterexamples."""

    def propose(
        self,
        spec_desc: str,
        counterexamples: list[dict[str, int]],
        attempt: int,
    ) -> Expr:
        """Propose a candidate `Expr` given the spec description and prior counterexamples."""


class MockRepairGenerator:
    """Offline, deterministic generator that repairs clamp expressions from counterexamples."""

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
    """Optional Groq-backed generator using ChatPromptTemplate-style prompt formatting."""

    SYSTEM_PROMPT = (
        "You are a neuro-symbolic program synthesizer. Return only a valid "
        "SynthForge AST using Var, Const, Add, Sub, and IteLe."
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
        """Format ChatPromptTemplate-style messages for the LLM call."""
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
            "Live Groq API parsing is deferred; use MockRepairGenerator for offline runs."
        )


def verify_with_repair(
    generator: CandidateGenerator,
    spec_desc: str,
    var_names: list[str],
    spec_z3: SpecZ3,
    max_attempts: int = 5,
    timeout_ms: int = 2000,
) -> RepairResult:
    """Iteratively propose, verify, and repair candidate expressions via Z3.

    Never marks an unverified expression as passed: returns `verified=False` and
    `expr=None` if `max_attempts` is exhausted without an `unsat` proof.
    """
    history: list[dict[str, int]] = []
    seen: set[tuple[tuple[str, int], ...]] = set()

    for attempt in range(max_attempts):
        candidate = generator.propose(spec_desc, list(history), attempt)
        cex = verify_spec(candidate, var_names, spec_z3, timeout_ms=timeout_ms)

        if cex is None:
            return RepairResult(verified=True, expr=candidate, history=history)

        key = tuple((name, cex[name]) for name in var_names)
        if key not in seen:
            seen.add(key)
            history.append(cex)

    return RepairResult(verified=False, expr=None, history=history)
