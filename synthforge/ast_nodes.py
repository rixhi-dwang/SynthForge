"""Typed expression AST for integer guardrails in SynthForge."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

import z3


class AstError(ValueError):
    """Raised when an AST node is constructed or evaluated with invalid inputs."""


def _require_expr(node: object, field_name: str) -> None:
    if not isinstance(node, Expr):
        raise AstError(
            f"Expected Expr for {field_name}, got {type(node).__name__}."
        )


class Expr(ABC):
    """Base class for integer guardrail AST expressions."""

    @abstractmethod
    def eval_py(self, env: dict[str, int]) -> int:
        """Evaluate the expression in Python given a concrete integer environment."""

    @abstractmethod
    def to_z3(self, env: dict[str, z3.ArithRef]) -> z3.ArithRef:
        """Compile the expression into a Z3 integer arithmetic term."""


@dataclass(frozen=True)
class Var(Expr):
    """Integer variable reference."""

    name: str

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise AstError(f"Var.name must be a non-empty string, got {self.name!r}.")

    def eval_py(self, env: dict[str, int]) -> int:
        if self.name not in env:
            raise KeyError(f"Variable {self.name!r} is missing from Python environment.")
        val = env[self.name]
        if not isinstance(val, int) or isinstance(val, bool):
            raise AstError(f"Variable {self.name!r} must be an int, got {type(val).__name__}.")
        return val

    def to_z3(self, env: dict[str, z3.ArithRef]) -> z3.ArithRef:
        if self.name not in env:
            raise KeyError(f"Variable {self.name!r} is missing from Z3 environment.")
        return env[self.name]


@dataclass(frozen=True)
class Const(Expr):
    """Integer constant literal."""

    value: int

    def __post_init__(self) -> None:
        # In Python, bool is a subclass of int; reject booleans explicitly.
        if not isinstance(self.value, int) or isinstance(self.value, bool):
            raise AstError(f"Const.value must be an int, got {type(self.value).__name__}.")

    def eval_py(self, env: dict[str, int]) -> int:
        return self.value

    def to_z3(self, env: dict[str, z3.ArithRef]) -> z3.ArithRef:
        return z3.IntVal(self.value)


@dataclass(frozen=True)
class Add(Expr):
    """Integer addition: left + right."""

    left: Expr
    right: Expr

    def __post_init__(self) -> None:
        _require_expr(self.left, "Add.left")
        _require_expr(self.right, "Add.right")

    def eval_py(self, env: dict[str, int]) -> int:
        return self.left.eval_py(env) + self.right.eval_py(env)

    def to_z3(self, env: dict[str, z3.ArithRef]) -> z3.ArithRef:
        return self.left.to_z3(env) + self.right.to_z3(env)


@dataclass(frozen=True)
class Sub(Expr):
    """Integer subtraction: left - right."""

    left: Expr
    right: Expr

    def __post_init__(self) -> None:
        _require_expr(self.left, "Sub.left")
        _require_expr(self.right, "Sub.right")

    def eval_py(self, env: dict[str, int]) -> int:
        return self.left.eval_py(env) - self.right.eval_py(env)

    def to_z3(self, env: dict[str, z3.ArithRef]) -> z3.ArithRef:
        return self.left.to_z3(env) - self.right.to_z3(env)


@dataclass(frozen=True)
class IteLe(Expr):
    """Conditional expression: left <= right ? then_br : else_br."""

    left: Expr
    right: Expr
    then_br: Expr
    else_br: Expr

    def __post_init__(self) -> None:
        _require_expr(self.left, "IteLe.left")
        _require_expr(self.right, "IteLe.right")
        _require_expr(self.then_br, "IteLe.then_br")
        _require_expr(self.else_br, "IteLe.else_br")

    def eval_py(self, env: dict[str, int]) -> int:
        if self.left.eval_py(env) <= self.right.eval_py(env):
            return self.then_br.eval_py(env)
        return self.else_br.eval_py(env)

    def to_z3(self, env: dict[str, z3.ArithRef]) -> z3.ArithRef:
        cond = self.left.to_z3(env) <= self.right.to_z3(env)
        return z3.If(cond, self.then_br.to_z3(env), self.else_br.to_z3(env))
