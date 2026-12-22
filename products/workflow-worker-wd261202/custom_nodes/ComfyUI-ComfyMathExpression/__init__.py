"""Minimal ComfyMathExpression node for workflow-worker bundles.

Provides the `ComfyMathExpression` class used by minimax-h3-lipsync workflow.
The implementation is intentionally small and safe: it evaluates a math expression
with a restricted namespace (no builtins, no attribute access).
"""

from __future__ import annotations

import ast
import math
import operator
from typing import Any

_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY_OPS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}
_CMP_OPS = {
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
}
_ALLOWED_NAMES = {
    name: getattr(math, name)
    for name in ("ceil", "floor", "sqrt", "log", "log2", "log10", "exp", "pow", "fabs")
}
_ALLOWED_NAMES.update({"min": min, "max": max, "round": round, "abs": abs, "int": int, "float": float})


def _eval(node: ast.AST, names: dict[str, Any]) -> Any:
    if isinstance(node, ast.Expression):
        return _eval(node.body, names)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float, bool)):
        return node.value
    if isinstance(node, ast.Name):
        if node.id in names:
            return names[node.id]
        if node.id in _ALLOWED_NAMES:
            return _ALLOWED_NAMES[node.id]
        raise NameError(f"name '{node.id}' is not allowed")
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
        return _BIN_OPS[type(node.op)](_eval(node.left, names), _eval(node.right, names))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
        return _UNARY_OPS[type(node.op)](_eval(node.operand, names))
    if isinstance(node, ast.BoolOp):
        vals = [_eval(v, names) for v in node.values]
        if isinstance(node.op, ast.And):
            out = True
            for v in vals:
                out = out and v
            return out
        if isinstance(node.op, ast.Or):
            out = False
            for v in vals:
                out = out or v
            return out
    if isinstance(node, ast.Compare):
        left = _eval(node.left, names)
        for op, comp in zip(node.ops, node.comparators):
            fn = _CMP_OPS.get(type(op))
            if fn is None:
                raise ValueError(f"comparison operator not allowed: {type(op).__name__}")
            right = _eval(comp, names)
            if not fn(left, right):
                return False
            left = right
        return True
    if isinstance(node, ast.IfExp):
        return _eval(node.body, names) if _eval(node.test, names) else _eval(node.orelse, names)
    if isinstance(node, ast.Call):
        fn = _eval(node.func, names)
        if fn not in _ALLOWED_NAMES.values():
            raise ValueError("function call not allowed")
        args = [_eval(a, names) for a in node.args]
        if node.keywords:
            raise ValueError("keyword args not allowed")
        return fn(*args)
    raise ValueError(f"expression node not allowed: {type(node).__name__}")


class ComfyMathExpression:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "expression": ("STRING", {"default": "a", "multiline": False}),
            },
            "optional": {
                # Keys match workflow JSON input names (ComfyUI passes them through).
                "values.a": ("FLOAT", {"default": 0.0, "forceInput": True}),
                "values.b": ("FLOAT", {"default": 0.0, "forceInput": True}),
                "values.c": ("FLOAT", {"default": 0.0, "forceInput": True}),
                "a": ("FLOAT", {"default": 0.0, "forceInput": True}),
                "b": ("FLOAT", {"default": 0.0, "forceInput": True}),
                "c": ("FLOAT", {"default": 0.0, "forceInput": True}),
            },
        }

    RETURN_TYPES = ("FLOAT", "INT")
    RETURN_NAMES = ("result_float", "result_int")
    FUNCTION = "eval_expression"
    CATEGORY = "math"

    def eval_expression(self, expression: str, **kwargs):
        names: dict[str, Any] = {}
        for k, v in kwargs.items():
            if v is None:
                continue
            # support both "values.a" and "a" styles
            names[k] = v
            if "." in k:
                names[k.split(".")[-1]] = v
        tree = ast.parse(str(expression), mode="eval")
        result = _eval(tree, names)
        if isinstance(result, bool):
            result = int(result)
        try:
            result_float = float(result)
        except Exception:
            result_float = 0.0
        try:
            result_int = int(round(result_float))
        except Exception:
            result_int = 0
        return (result_float, result_int)


NODE_CLASS_MAPPINGS = {
    "ComfyMathExpression": ComfyMathExpression,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "ComfyMathExpression": "ComfyMathExpression (safe)",
}
