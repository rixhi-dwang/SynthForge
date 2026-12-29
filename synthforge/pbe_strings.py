"""Programming-by-Example (PBE) string-wrangling DSL and synthesizer for SynthForge."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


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

    def apply(self, value: str) -> str:
        return value.replace(self.old, self.new)

    def describe(self) -> str:
        return f"Replace({self.old!r}, {self.new!r})"


@dataclass(frozen=True)
class SplitPart(StrOp):
    """Split on `sep` and return the part at `index` (or '' if out of bounds)."""

    sep: str
    index: int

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
        current = value
        for step in self.steps:
            current = step.apply(current)
        return current

    def describe(self) -> str:
        """Return a readable pipeline description."""
        if not self.steps:
            return "InputStr()"
        return " |> ".join(step.describe() for step in self.steps)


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
    """Return the first candidate pipeline consistent with all `(inp, out)` examples."""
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
    matches = _consistent_candidates(examples, candidates)
    if len(matches) <= 1:
        return None

    ambiguity: dict[str, dict[str, str]] = {}
    for probe in probe_inputs:
        outputs = {prog.describe(): prog.eval_str(probe) for prog in matches}
        if len(set(outputs.values())) > 1:
            ambiguity[probe] = outputs

    return ambiguity if ambiguity else None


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
