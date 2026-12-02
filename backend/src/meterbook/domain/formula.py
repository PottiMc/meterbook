"""Formulas for virtual meters.

Syntax: meter references in square brackets, numbers, ``+ - * /`` and
parentheses, e.g. ``[2] - [5]`` (house without heat pump) or ``[7] / [5]``
(heat / electricity = coefficient of performance).

Linear formulas (sums and differences of meters, multiplied by constants) are
evaluated per day, so the virtual meter gets a normal daily series with
forecast and costs. Other formulas (ratios) are evaluated on the totals of a
period.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass

from ..messages import Msg


class FormulaError(ValueError):
    pass


_BIN_OPS = (ast.Add, ast.Sub, ast.Mult, ast.Div)


def _ref(node: ast.AST) -> str | None:
    if isinstance(node, ast.List) and len(node.elts) == 1:
        elt = node.elts[0]
        if isinstance(elt, ast.Constant) and isinstance(elt.value, int) and not isinstance(elt.value, bool):
            return str(elt.value)
    return None


def _validate(node: ast.AST) -> None:
    if isinstance(node, ast.Expression):
        return _validate(node.body)
    if _ref(node) is not None:
        return
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        return _validate(node.operand)
    if isinstance(node, ast.BinOp) and isinstance(node.op, _BIN_OPS):
        _validate(node.left)
        _validate(node.right)
        return
    raise FormulaError(Msg("formula.invalid_element", "Allowed are meters like [12], numbers, + - * / and parentheses."))


def _eval(node: ast.AST, values: dict[str, float]) -> float:
    if isinstance(node, ast.Expression):
        return _eval(node.body, values)
    ref = _ref(node)
    if ref is not None:
        return values.get(ref, 0.0)
    if isinstance(node, ast.Constant):
        return float(node.value)
    if isinstance(node, ast.UnaryOp):
        v = _eval(node.operand, values)
        return -v if isinstance(node.op, ast.USub) else v
    assert isinstance(node, ast.BinOp)
    left, right = _eval(node.left, values), _eval(node.right, values)
    if isinstance(node.op, ast.Add):
        return left + right
    if isinstance(node.op, ast.Sub):
        return left - right
    if isinstance(node.op, ast.Mult):
        return left * right
    if right == 0:
        raise ZeroDivisionError
    return left / right


def _has_ref(node: ast.AST) -> bool:
    return any(_ref(n) is not None for n in ast.walk(node))


def _linear(node: ast.AST) -> bool:
    if isinstance(node, ast.Expression):
        return _linear(node.body)
    if isinstance(node, ast.BinOp):
        if isinstance(node.op, (ast.Add, ast.Sub)):
            return _linear(node.left) and _linear(node.right)
        if isinstance(node.op, ast.Mult):
            if _has_ref(node.left) and _has_ref(node.right):
                return False
            return _linear(node.left) and _linear(node.right)
        if isinstance(node.op, ast.Div):
            return not _has_ref(node.right) and _linear(node.left)
    if isinstance(node, ast.UnaryOp):
        return _linear(node.operand)
    return True


@dataclass(frozen=True)
class Formula:
    text: str
    tree: ast.Expression
    references: frozenset[str]
    linear: bool

    def evaluate(self, values: dict[str, float]) -> float | None:
        """Value for the given reference values; ``None`` on division by zero."""
        try:
            return _eval(self.tree, values)
        except ZeroDivisionError:
            return None

    def coefficients(self) -> dict[str, float]:
        """Per-reference factor of a linear formula."""
        base = self.evaluate({}) or 0.0
        return {ref: (self.evaluate({ref: 1.0}) or 0.0) - base for ref in self.references}


def parse(text: str) -> Formula:
    try:
        tree = ast.parse(text.strip(), mode="eval")
    except SyntaxError as exc:
        raise FormulaError(Msg("formula.unreadable", f"Formula not readable: {exc.msg}", error=exc.msg)) from exc
    _validate(tree)
    refs = frozenset(_ref(n) for n in ast.walk(tree) if _ref(n) is not None)  # type: ignore[misc]
    if not refs:
        raise FormulaError(Msg("formula.no_meter", "The formula must contain at least one meter like [12]."))
    formula = Formula(text=text.strip(), tree=tree, references=refs, linear=_linear(tree))
    if formula.linear and abs(formula.evaluate({}) or 0.0) > 1e-12:
        raise FormulaError(Msg("formula.constant_in_sum", "A sum formula must not contain a fixed surcharge (e.g. “+ 5”)."))
    return formula
