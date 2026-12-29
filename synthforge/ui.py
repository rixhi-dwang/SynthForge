"""Optional Streamlit web interface for SynthForge v0.1."""

from __future__ import annotations

import os

import streamlit as st
import z3

from synthforge.cegis import CLAMP_CANDIDATES, CegisError, run_cegis
from synthforge.guardrail import MockRepairGenerator, verify_with_repair
from synthforge.pbe_strings import (
    STRING_CANDIDATES,
    find_ambiguity,
    synthesize_from_examples,
)
from synthforge.verifier import VerificationUnknownError


def _clamp_spec_z3(env: dict[str, z3.ArithRef], out: z3.ArithRef) -> z3.BoolRef:
    """Formal specification for clamp(x, low, high) when low <= high."""
    x, low, high = env["x"], env["low"], env["high"]
    expected = z3.If(x < low, low, z3.If(x > high, high, x))
    return z3.Implies(
        low <= high,
        z3.And(out >= low, out <= high, out == expected),
    )


def _parse_examples(raw: str) -> tuple[list[tuple[str, str]], list[str]]:
    """Parse newline-separated `input=output` lines into pairs and error messages."""
    examples: list[tuple[str, str]] = []
    errors: list[str] = []
    for line_no, line in enumerate(raw.splitlines(), start=1):
        if not line.strip():
            continue
        inp, sep, out = line.partition("=")
        if not sep:
            errors.append(f"Line {line_no}: expected 'input=output', got {line!r}")
            continue
        examples.append((inp, out))
    return examples, errors


def main() -> None:
    """Render the SynthForge 3-tab Streamlit workbench."""
    st.set_page_config(page_title="SynthForge v0.1", layout="wide")
    st.title("SynthForge v0.1")
    st.caption("Neuro-symbolic CEGIS verifier, guardrail repair loop, and PBE string workbench.")

    tab_cegis, tab_guardrail, tab_pbe = st.tabs(
        ["Z3 Clamp CEGIS", "Guardrail Repair", "PBE String Workbench"]
    )

    with tab_cegis:
        st.subheader("Z3 Clamp CEGIS")
        max_iters = st.number_input("Max iterations", min_value=1, max_value=50, value=20)
        timeout_ms = st.number_input("Z3 timeout (ms)", min_value=100, max_value=10000, value=2000)

        if st.button("Run Clamp CEGIS", type="primary"):
            try:
                expr, history = run_cegis(
                    CLAMP_CANDIDATES,
                    ["x", "low", "high"],
                    _clamp_spec_z3,
                    max_iters=int(max_iters),
                    timeout_ms=int(timeout_ms),
                )
                st.success("Verified `clamp(x, low, high)` against Z3 specification.")
                st.write("**Counterexample History**")
                st.table(history)
                st.write("**Verified AST Expression**")
                st.code(repr(expr), language="python")
            except (CegisError, VerificationUnknownError) as exc:
                st.error(f"Verification failed: {exc}")

    with tab_guardrail:
        st.subheader("Guardrail Repair Loop")
        has_groq_key = bool(os.getenv("GROQ_API_KEY"))
        if has_groq_key:
            st.success("GroqGenerator status: `GROQ_API_KEY` detected.")
        else:
            st.warning(
                "GroqGenerator status: `GROQ_API_KEY` is missing (fail-loud boundary active). "
                "Running offline with `MockRepairGenerator`."
            )

        max_attempts = st.number_input("Max repair attempts", min_value=1, max_value=20, value=5)
        if st.button("Run Guardrail Repair", type="primary"):
            result = verify_with_repair(
                generator=MockRepairGenerator(),
                spec_desc="clamp(x, low, high) within [low, high] when low <= high",
                var_names=["x", "low", "high"],
                spec_z3=_clamp_spec_z3,
                max_attempts=int(max_attempts),
            )
            if result.verified:
                st.success(f"Verified after {len(result.history)} counterexample(s).")
            else:
                st.error("Repair exhausted max_attempts without verification.")

            if result.history:
                st.write("**Counterexamples Caught**")
                st.table(result.history)
            st.write("**Final Expression**")
            st.code(repr(result.expr), language="python")

    with tab_pbe:
        st.subheader("PBE String Workbench")
        col1, col2 = st.columns(2)
        with col1:
            examples_raw = st.text_area(
                "Examples (`input=output`, one per line)",
                value="  alice  =alice",
                height=140,
            )
        with col2:
            probes_raw = st.text_area(
                "Probe inputs (one per line)",
                value="  BOB  ",
                height=140,
            )

        examples, parse_errors = _parse_examples(examples_raw)
        probes = [line for line in probes_raw.splitlines() if line]

        for err in parse_errors:
            st.error(err)

        if examples and not parse_errors:
            prog = synthesize_from_examples(examples, STRING_CANDIDATES)
            ambiguity = find_ambiguity(examples, STRING_CANDIDATES, probes)

            if prog is None:
                st.error("No candidate pipeline matches all provided examples.")
            else:
                st.success(f"Inferred pipeline: `{prog.describe()}`")

            if ambiguity:
                st.warning("Ambiguity detected on probe inputs — provide a distinguishing example:")
                st.json(ambiguity)
            elif probes and prog is not None:
                st.info("No ambiguity detected across the provided probe inputs.")


if __name__ == "__main__":
    main()
