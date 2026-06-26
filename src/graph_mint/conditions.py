from __future__ import annotations

import ast
from typing import Any


class ConditionError(ValueError):
    """Raised when an edge condition uses syntax outside the safe subset."""


# YAML-style literals are written in lowercase inside conditions (true/false/null).
# They parse as plain identifiers, so map them to their Python equivalents here.
_NAME_LITERALS: dict[str, Any] = {
    "true": True,
    "false": False,
    "null": None,
    "always": True,
}

_COMPARATORS = {
    ast.Eq: lambda a, b: a == b,
    ast.NotEq: lambda a, b: a != b,
    ast.Lt: lambda a, b: a < b,
    ast.LtE: lambda a, b: a <= b,
    ast.Gt: lambda a, b: a > b,
    ast.GtE: lambda a, b: a >= b,
}


def evaluate_condition(condition: str, state: dict[str, Any]) -> bool:
    """Evaluate an edge condition against `state` using a safe AST subset.

    Allowed: boolean ops (and/or/not), comparisons (==,!=,<,<=,>,>=), attribute
    access on a single `state` object, literals (str/num/bool/None), the YAML
    literals true/false/null, and the token `always` (meaning True). Anything else
    raises ConditionError.
    """
    text = condition.strip()
    if text == "always":
        return True

    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError as exc:
        raise ConditionError(f"could not parse condition '{condition}': {exc}") from exc

    return bool(_eval_node(tree.body, condition, state))


def _eval_node(node: ast.AST, condition: str, state: dict[str, Any]) -> Any:
    if isinstance(node, ast.BoolOp):
        if isinstance(node.op, ast.And):
            return all(_eval_node(v, condition, state) for v in node.values)
        if isinstance(node.op, ast.Or):
            return any(_eval_node(v, condition, state) for v in node.values)
        raise ConditionError(f"unsupported boolean operator in '{condition}'")

    if isinstance(node, ast.UnaryOp):
        if isinstance(node.op, ast.Not):
            return not _eval_node(node.operand, condition, state)
        raise ConditionError(f"unsupported unary operator in '{condition}'")

    if isinstance(node, ast.Compare):
        if len(node.ops) != 1 or len(node.comparators) != 1:
            raise ConditionError(f"chained comparisons are not allowed in '{condition}'")
        op_type = type(node.ops[0])
        comparator = _COMPARATORS.get(op_type)
        if comparator is None:
            raise ConditionError(f"unsupported comparison operator in '{condition}'")
        left = _eval_node(node.left, condition, state)
        right = _eval_node(node.comparators[0], condition, state)
        return comparator(left, right)

    if isinstance(node, ast.Attribute):
        if not isinstance(node.value, ast.Name) or node.value.id != "state":
            raise ConditionError(
                f"attribute access is only allowed on 'state' in '{condition}'"
            )
        return state.get(node.attr)

    if isinstance(node, ast.Name):
        if node.id in _NAME_LITERALS:
            return _NAME_LITERALS[node.id]
        raise ConditionError(f"unknown identifier '{node.id}' in '{condition}'")

    if isinstance(node, ast.Constant):
        return node.value

    raise ConditionError(
        f"disallowed expression element {type(node).__name__} in '{condition}'"
    )
