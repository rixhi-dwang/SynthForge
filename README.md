# SynthForge v0.1

Neuro-symbolic **CEGIS** (Counterexample-Guided Inductive Synthesis) engine combining a typed integer AST + Z3 SMT verifier, a counterexample-driven guardrail repair loop, and a Programming-by-Example (PBE) string-wrangling DSL.

## Problem & Goal

AI-generated expressions and heuristic data transformations often pass a handful of unit tests while failing on edge cases. SynthForge demonstrates how **symbolic reasoning and Z3 SMT verification** catch counterexamples, feed them back into candidate repair, and surface ambiguity instead of silently guessing.

Core loop: **Generate -> Verify (Z3) -> Extract Counterexample -> Refine -> Verify Again**.

## Architecture

```text
+-------------------------------------------------------------------+
|                 CLI (cli.py)  &  Web UI (ui.py)                   |
+-----------+--------------------+---------------------+------------+
            |                    |                     |
            v                    v                     v
+-------------------+  +--------------------+  +--------------------+
| CEGIS Engine      |  | Guardrail Layer    |  | String PBE DSL     |
| (cegis.py)        |  | (guardrail.py)     |  | (pbe_strings.py)   |
| - cegis_synthesize|  | - parse_ast_json   |  | - Pipe(StrOp, ...) |
| - CandidatePool   |  | - MockRepairGen    |  | - synthesize_pbe   |
| - cex caching     |  | - GroqGen (stub)   |  | - find_ambiguity   |
+---------+---------+  +---------+----------+  +--------------------+
          |                      |
          +----------+-----------+
                     v
+-------------------------------------------------------------------+
|               Typed AST + Z3 SMT Referee                          |
|  ast_nodes.py: Var, Const, Add, Sub, IteLe (eval_py + to_z3)      |
|  verifier.py:  verify_spec_detailed -> sat | unsat | unknown      |
+-------------------------------------------------------------------+
```

## What Is Implemented vs. Mocked

**Implemented and working:**
- **Typed AST (`ast_nodes.py`)**: `Var`, `Const`, `Add`, `Sub`, `IteLe` with input validation, `eval_py`, and `to_z3`.
- **Z3 Verifier (`verifier.py`)**: Encodes `Exists vars, Not(spec_z3(vars, prog_out))` with explicit timeout and structured `VerificationResult` (`unsat`, `sat`, `unknown`). Never treats `unknown` or timeout as verified.
- **CEGIS Engine (`cegis.py`)**: Pluggable `CandidateGenerator` protocol, `cegis_synthesize`, `CandidatePoolGenerator`, and `run_cegis` with counterexample caching.
- **AST Parser & Validator (`guardrail.py`)**: `parse_ast_json` validates JSON/dict ASTs and variable allowlists before AST construction.
- **PBE String DSL (`pbe_strings.py`)**: `InputStr`, `Trim`, `Lower`, `Upper`, `Replace`, `SplitPart`, `Slice`, `Pipe`, `enumerate_string_candidates`, `find_ambiguity`, and `synthesize_pbe` (which distinguishes `unique_in_dsl`, `ambiguous`, and `unsatisfiable` without silently guessing).
- **CLI & Streamlit UI (`cli.py`, `ui.py`)**: `verify-clamp`, `repair-guardrail`, `synth-string`, and a 3-tab Streamlit workbench.

**Mocked or incomplete:**
- **`MockRepairGenerator` (`guardrail.py`)**: Deterministic offline heuristic mock tailored to `clamp(x, low, high)` counterexamples.
- **`GroqGenerator` (`guardrail.py`)**: Optional stub that formats prompt messages and checks `GROQ_API_KEY` (fails loud if unset; live Groq HTTP/SDK parsing is not wired yet).

## Installation & Usage

```bash
pip install -e ".[dev,ui]"
```

Run tests:
```bash
python -m pytest -v
```

Run CLI walkthrough:
```bash
python -m synthforge.cli verify-clamp
python -m synthforge.cli repair-guardrail
python -m synthforge.cli synth-string --example "  alice  =alice" --probe "  BOB  "
```

Run Web UI:
```bash
python -m streamlit run synthforge/ui.py
```

## Concrete Failure & Ambiguity Examples

1. **Integer Guardrail (`clamp` / `verifier.py`)**:
   A lower-bound-only candidate `IteLe(Var('x'), Var('low'), Var('low'), Var('x'))` fails `verify_spec` with counterexample `{'x': 2, 'low': 0, 'high': 1}` (output `2` violates `[0, 1]`).
2. **Guardrail Exhaustion (`guardrail.py`)**:
   When `AlwaysBuggyGenerator` exhausts `max_attempts=3`, `verify_with_repair` returns `RepairResult(verified=False, expr=None, history=[...])` without fabricating success.
3. **PBE String Ambiguity (`pbe_strings.py`)**:
   Given only `("  alice  ", "alice")`, both `Trim()` and `Trim() |> Lower()` match. `synthesize_pbe` reports `status="ambiguous"` with `program=None`, and probing `"  BOB  "` surfaces `{'  BOB  ': {'Trim()': 'BOB', 'Trim() |> Lower()': 'bob', ...}}`.

## Current Limitations & Roadmap

- Integer DSL is currently limited to `Var`, `Const`, `Add`, `Sub`, `IteLe` (no multiplication, division, or arrays).
- PBE string synthesis searches a finite enumerated DSL (`STRING_CANDIDATES` / `enumerate_string_candidates`) and validates against finite examples rather than formal string SMT specifications.
- **Next milestone**: Wire live `GroqGenerator` HTTP/SDK calls through `parse_ast_json` + `cegis_synthesize` with structured counterexample feedback.
