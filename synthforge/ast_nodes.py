"""Typed expression AST for integer guardrails in SynthForge."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

import z3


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

    def eval_py(self, env: dict[str, int]) -> int:
        return env[self.name]

    def to_z3(self, env: dict[str, z3.ArithRef]) -> z3.ArithRef:
        return env[self.name]


@dataclass(frozen=True)
class Const(Expr):
    """Integer constant literal."""

    value: int

    def eval_py(self, env: dict[str, int]) -> int:
        return self.value

    def to_z3(self, env: dict[str, z3.ArithRef]) -> z3.ArithRef:
        return z3.IntVal(self.value)


@dataclass(frozen=True)
class Add(Expr):
    """Integer addition: left + right."""

    left: Expr
    right: Expr

    def eval_py(self, env: dict[str, int]) -> int:
        return self.left.eval_py(env) + self.right.eval_py(env)

    def to_z3(self, env: dict[str, z3.ArithRef]) -> z3.ArithRef:
        return self.left.to_z3(env) + self.right.to_z3(env)


@dataclass(frozen=True)
class Sub(Expr):
    """Integer subtraction: left - right."""

    left: Expr
    right: Expr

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

    def eval_py(self, env: dict[str, int]) -> int:
        if self.left.eval_py(env) <= self.right.eval_py(env):
            return self.then_br.eval_py(env)
        return self.else_br.eval_py(env)

    def to_z3(self, env: dict[str, z3.ArithRef]) -> z3.ArithRef:
        cond = self.left.to_z3(env) <= self.right.to_z3(env)
        return z3.If(cond, self.then_br.to_z3(env), self.else_br.to_z3(env))
