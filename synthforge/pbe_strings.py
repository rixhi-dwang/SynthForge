"""Programming-by-Example (PBE) string-wrangling DSL and synthesizer for SynthForge."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Literal, NamedTuple


class PbeValidationError(ValueError):
    """Raised when a PBE DSL operation or example set is invalid."""


class StrOp(ABC):
    """Base class for string-wrangling DSL operations."""

    @abstractmethod
    def apply(self, value: str) -> str:
        """Apply this operation to `value` and return the transformed string."""

    @abstractmethod
    def describe(self) -> str:
        """Return a short human-readable representation of this operation."""


@dataclass(frozen=True)
class InputStr(StrOp):
    """Identity operation returning the current string value."""

    def apply(self, value: str) -> str:
        return value

    def describe(self) -> str:
        return "InputStr()"


@dataclass(frozen=True)
class Trim(StrOp):
    """Strip leading and trailing whitespace."""

    def apply(self, value: str) -> str:
        return value.strip()

    def describe(self) -> str:
        return "Trim()"


@dataclass(frozen=True)
class Lower(StrOp):
    """Convert string to lowercase."""

    def apply(self, value: str) -> str:
        return value.lower()

    def describe(self) -> str:
        return "Lower()"


@dataclass(frozen=True)
class Upper(StrOp):
    """Convert string to uppercase."""

    def apply(self, value: str) -> str:
        return value.upper()

    def describe(self) -> str:
        return "Upper()"


@dataclass(frozen=True)
class Replace(StrOp):
    """Replace occurrences of `old` with `new`."""

    old: str
    new: str

    def __post_init__(self) -> None:
        if not isinstance(self.old, str) or self.old == "":
            raise PbeValidationError("Replace.old must be a non-empty string.")
        if not isinstance(self.new, str):
            raise PbeValidationError("Replace.new must be a string.")

    def apply(self, value: str) -> str:
        return value.replace(self.old, self.new)

    def describe(self) -> str:
        return f"Replace({self.old!r}, {self.new!r})"


@dataclass(frozen=True)
class SplitPart(StrOp):
    """Split on `sep` and return the part at `index` (or '' if out of bounds)."""

    sep: str
    index: int

    def __post_init__(self) -> None:
        if not isinstance(self.sep, str) or self.sep == "":
            raise PbeValidationError("SplitPart.sep must be a non-empty string.")
        if not isinstance(self.index, int) or isinstance(self.index, bool):
            raise PbeValidationError("SplitPart.index must be an integer.")

    def apply(self, value: str) -> str:
        parts = value.split(self.sep)
        if -len(parts) <= self.index < len(parts):
            return parts[self.index]
        return ""

    def describe(self) -> str:
        return f"SplitPart({self.sep!r}, {self.index})"


@dataclass(frozen=True)
class Slice(StrOp):
    """Slice string with `[start:end]`."""

    start: int | None
    end: int | None

    def __post_init__(self) -> None:
        for bound, name in ((self.start, "start"), (self.end, "end")):
            if bound is not None and (not isinstance(bound, int) or isinstance(bound, bool)):
                raise PbeValidationError(f"Slice.{name} must be int or None.")

    def apply(self, value: str) -> str:
        return value[self.start : self.end]

    def describe(self) -> str:
        return f"Slice({self.start}, {self.end})"


@dataclass(frozen=True)
class Pipe:
    """Sequential pipeline of string operations."""

    steps: tuple[StrOp, ...]

    def eval_str(self, value: str) -> str:
        """Evaluate all steps in sequence starting from `value`."""
        if not isinstance(value, str):
            raise PbeValidationError(f"Input value must be a str, got {type(value).__name__}.")
        current = value
        for step in self.steps:
            current = step.apply(current)
        return current

    def describe(self) -> str:
        """Return a readable pipeline description."""
        if not self.steps:
            return "InputStr()"
        return " |> ".join(step.describe() for step in self.steps)


PbeStatus = Literal["unique_in_dsl", "ambiguous", "unsatisfiable"]


class PbeSynthesisResult(NamedTuple):
    """Structured PBE synthesis result distinguishing uniqueness, ambiguity, and failure.

    Note: `unique_in_dsl` means exactly one candidate in the searched DSL matched
    the finite examples—it is NOT a formal proof of global correctness.
    """

    status: PbeStatus
    program: Pipe | None
    matching_programs: list[Pipe]
    ambiguity: dict[str, dict[str, str]] | None
    explanation: str


def validate_examples(examples: list[tuple[str, str]]) -> str | None:
    """Validate `(inp, out)` pairs; return a contradiction reason if inconsistent."""
    if not examples:
        raise PbeValidationError("examples must be a non-empty list of (input, output) pairs.")
    seen: dict[str, str] = {}
    for inp, out in examples:
        if not isinstance(inp, str) or not isinstance(out, str):
            raise PbeValidationError("Each example must be a (str, str) tuple.")
        if inp in seen and seen[inp] != out:
            return (
                f"Contradictory examples for input {inp!r}: "
                f"expected both {seen[inp]!r} and {out!r}."
            )
        seen[inp] = out
    return None


def _consistent_candidates(
    examples: list[tuple[str, str]],
    candidates: list[Pipe],
) -> list[Pipe]:
    """Return all candidate pipelines that match every `(inp, out)` example."""
    return [
        cand
        for cand in candidates
        if all(cand.eval_str(inp) == out for inp, out in examples)
    ]


def synthesize_from_examples(
    examples: list[tuple[str, str]],
    candidates: list[Pipe],
) -> Pipe | None:
    """Return the first candidate pipeline consistent with all `(inp, out)` examples.

    Prefer `synthesize_pbe` when you need to reject ambiguous matches instead of
    selecting the first consistent candidate.
    """
    if validate_examples(examples) is not None:
        return None
    matches = _consistent_candidates(examples, candidates)
    return matches[0] if matches else None


def find_ambiguity(
    examples: list[tuple[str, str]],
    candidates: list[Pipe],
    probe_inputs: list[str],
) -> dict[str, dict[str, str]] | None:
    """Surface probe inputs where multiple consistent programs disagree.

    Returns `{probe_input: {program_desc: output}}` for any probe input where
    consistent candidates produce differing outputs, or `None` if unambiguous.
    """
    if validate_examples(examples) is not None:
        return None
    matches = _consistent_candidates(examples, candidates)
    if len(matches) <= 1:
        return None

    ambiguity: dict[str, dict[str, str]] = {}
    for probe in probe_inputs:
        outputs = {prog.describe(): prog.eval_str(probe) for prog in matches}
        if len(set(outputs.values())) > 1:
            ambiguity[probe] = outputs

    return ambiguity if ambiguity else None


def synthesize_pbe(
    examples: list[tuple[str, str]],
    candidates: list[Pipe],
    probe_inputs: list[str] | None = None,
) -> PbeSynthesisResult:
    """Synthesize a PBE pipeline without silently guessing when multiple candidates match."""
    contradiction = validate_examples(examples)
    if contradiction is not None:
        return PbeSynthesisResult(
            status="unsatisfiable",
            program=None,
            matching_programs=[],
            ambiguity=None,
            explanation=contradiction,
        )

    matches = _consistent_candidates(examples, candidates)
    if not matches:
        return PbeSynthesisResult(
            status="unsatisfiable",
            program=None,
            matching_programs=[],
            ambiguity=None,
            explanation="No candidate in the searched DSL matches all supplied examples.",
        )

    if len(matches) == 1:
        return PbeSynthesisResult(
            status="unique_in_dsl",
            program=matches[0],
            matching_programs=matches,
            ambiguity=None,
            explanation=(
                f"Uniquely identified {matches[0].describe()} within the searched DSL "
                f"(consistent with {len(examples)} example(s); not globally verified)."
            ),
        )

    probes = probe_inputs or []
    ambiguity = find_ambiguity(examples, matches, probes)
    descs = [m.describe() for m in matches]
    explanation = (
        f"{len(matches)} candidates in the DSL satisfy all {len(examples)} example(s): "
        f"{', '.join(descs)}. "
    )
    if ambiguity:
        explanation += f"They disagree on probe input(s): {list(ambiguity.keys())}."
    else:
        explanation += "Supply distinguishing examples or probe inputs to disambiguate."

    return PbeSynthesisResult(
        status="ambiguous",
        program=None,
        matching_programs=matches,
        ambiguity=ambiguity,
        explanation=explanation,
    )


def enumerate_string_candidates(
    separators: tuple[str, ...] = ("@", "-", "_"),
) -> list[Pipe]:
    """Deterministically enumerate common 1-step, 2-step, and 3-step DSL pipelines."""
    candidates: list[Pipe] = [
        Pipe((InputStr(),)),
        Pipe((Trim(),)),
        Pipe((Trim(), Lower())),
        Pipe((Trim(), Upper())),
        Pipe((Trim(), Slice(0, 3))),
    ]
    for sep in separators:
        candidates.append(Pipe((Trim(), SplitPart(sep, 0))))
        candidates.append(Pipe((Trim(), SplitPart(sep, 1))))
        candidates.append(Pipe((Trim(), SplitPart(sep, 0), Lower())))
        candidates.append(Pipe((Trim(), SplitPart(sep, 1), Lower())))
    candidates.extend(
        [
            Pipe((Trim(), Replace("_", "-"), Lower())),
            Pipe((Trim(), Replace(" ", "_"), Lower())),
        ]
    )
    # Deduplicate while preserving deterministic order.
    return list(dict.fromkeys(candidates))


STRING_CANDIDATES: list[Pipe] = [
    Pipe((InputStr(),)),
    Pipe((Trim(),)),
    Pipe((Trim(), Lower())),
    Pipe((Trim(), Upper())),
    Pipe((Trim(), SplitPart("@", 0))),
    Pipe((Trim(), SplitPart("@", 0), Lower())),
    Pipe((Trim(), SplitPart("@", 1), Lower())),
    Pipe((Trim(), Replace("_", "-"), Lower())),
    Pipe((Trim(), Replace(" ", "_"), Lower())),
    Pipe((Trim(), SplitPart("-", 1))),
    Pipe((Trim(), Slice(0, 3))),
]
