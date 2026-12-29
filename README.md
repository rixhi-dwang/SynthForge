# SynthForge v0.1

Neuro-symbolic **CEGIS** (Counterexample-Guided Inductive Synthesis) engine combining a typed AST + Z3 SMT referee, a counterexample-driven guardrail repair loop, and a Programming-by-Example (PBE) string-wrangling DSL.

## Architecture (v0.1)

```text
+-------------------------------------------------------------------+
|                        SynthForge CLI                             |
|       verify-clamp   |   repair-guardrail   |   synth-string      |
+-----------+--------------------+---------------------+------------+
            |                    |                     |
            v                    v                     v
+-------------------+  +--------------------+  +--------------------+
| CEGIS Loop        |  | Guardrail Repair   |  | String PBE DSL     |
| (cegis.py)        |  | (guardrail.py)     |  | (pbe_strings.py)   |
| - eval_py filter  |  | - Mock / Groq gen  |  | - Pipe(StrOp, ...) |
| - cex caching     |  | - retry + history  |  | - find_ambiguity   |
+---------+---------+  +---------+----------+  +--------------------+
          |                      |
          +----------+-----------+
                     v
+-------------------------------------------------------------------+
|               Typed AST + Z3 SMT Referee                          |
|  ast_nodes.py: Var, Const, Add, Sub, IteLe (eval_py + to_z3)      |
|  verifier.py:  verify_spec -> sat (counterexample) | unsat (None) |
+-------------------------------------------------------------------+
```

## Test Status

All **7/7** `pytest` tests pass:

```bash
python -m pytest -v
```

## CLI Walkthrough

```bash
python -m synthforge.cli verify-clamp
python -m synthforge.cli repair-guardrail
python -m synthforge.cli synth-string --example "  alice  =alice" --probe "  BOB  "
```

## Run Web UI

```bash
python -m streamlit run synthforge/ui.py
```

## Concrete Failure & Ambiguity Examples

1. **Integer Guardrail (`clamp` / `verifier.py`)**:
   A lower-bound-only candidate `IteLe(Var('x'), Var('low'), Var('low'), Var('x'))` fails `verify_spec` with counterexample `{'x': 2, 'low': 0, 'high': 1}` (since `x = 2 > high = 1`, output `2` violates `[0, 1]`).

2. **Guardrail Repair Exhaustion (`guardrail.py`)**:
   When `AlwaysBuggyGenerator` is run with `max_attempts=3`, `verify_with_repair` refuses to fabricate success and returns `RepairResult(verified=False, expr=None, history=[...])`.

3. **PBE String Ambiguity (`pbe_strings.py`)**:
   Given only `("  alice  ", "alice")`, both `Trim()` and `Trim() |> Lower()` match. Probing `"  BOB  "` surfaces:
   `{'  BOB  ': {'Trim()': 'BOB', 'Trim() |> Lower()': 'bob', ...}}` so callers can request a distinguishing example instead of silently guessing.
