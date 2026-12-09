"""Built-in functions for OpenUI Lang 1.1 (§3.4, §3.5)."""

from __future__ import annotations

import math
from typing import Any, Callable

from .coercion import (
    is_loosely_equal,
    is_numeric_for_sort,
    js_round,
    locale_sort_key,
    normalize_num,
    to_js_string,
    to_number,
)

BUILTIN_FUNCTIONS = frozenset(
    {
        "Count",
        "First",
        "Last",
        "Sum",
        "Avg",
        "Min",
        "Max",
        "Filter",
        "Sort",
        "Round",
        "Abs",
        "Floor",
        "Ceil",
        "Each",
    }
)

BUILTIN_ACTIONS = frozenset({"Set", "Reset", "Run", "ToAssistant", "OpenUrl", "Action"})


def get_dot_path(obj: Any, path: str) -> Any:
    """Resolve a dot-separated field path like 'customer.name'."""
    if not path:
        return obj
    cur = obj
    for part in path.split("."):
        if cur is None:
            return None
        if isinstance(cur, dict):
            cur = cur.get(part)
        elif isinstance(cur, list):
            if part == "length":
                cur = len(cur)
            else:
                try:
                    idx = int(part)
                    cur = cur[idx] if 0 <= idx < len(cur) else None
                except ValueError:
                    cur = [get_dot_path(el, part) for el in cur]
        else:
            return None
    return cur


def _map_numeric(val: Any, fn: Callable[[float], float | int]) -> Any:
    if isinstance(val, list):
        return [_map_numeric(x, fn) for x in val]
    return fn(to_number(val))


def eval_builtin(name: str, args: list[Any]) -> Any:
    """Evaluate a pure built-in function (except @Each which is handled by the evaluator)."""
    if name == "Count":
        arr = args[0] if args else None
        return len(arr) if isinstance(arr, list) else 0

    if name == "First":
        arr = args[0] if args else None
        return arr[0] if isinstance(arr, list) and len(arr) > 0 else None

    if name == "Last":
        arr = args[0] if args else None
        return arr[-1] if isinstance(arr, list) and len(arr) > 0 else None

    if name == "Sum":
        arr = args[0] if args else None
        if not isinstance(arr, list):
            return 0
        return normalize_num(sum(to_number(x) for x in arr))

    if name == "Avg":
        arr = args[0] if args else None
        if not isinstance(arr, list) or len(arr) == 0:
            return 0
        return normalize_num(sum(to_number(x) for x in arr) / len(arr))

    if name == "Min":
        arr = args[0] if args else None
        if not isinstance(arr, list) or len(arr) == 0:
            return 0
        return normalize_num(min(to_number(x) for x in arr))

    if name == "Max":
        arr = args[0] if args else None
        if not isinstance(arr, list) or len(arr) == 0:
            return 0
        return normalize_num(max(to_number(x) for x in arr))

    if name == "Filter":
        arr = args[0] if len(args) > 0 else None
        if not isinstance(arr, list):
            return []
        field = to_js_string(args[1]) if len(args) > 1 and args[1] is not None else ""
        op = to_js_string(args[2]) if len(args) > 2 and args[2] is not None else "=="
        if op == "":
            op = "=="
        target = args[3] if len(args) > 3 else None

        out: list[Any] = []
        for item in arr:
            val = get_dot_path(item, field) if field else item
            if op == "==":
                ok = is_loosely_equal(val, target)
            elif op == "!=":
                ok = not is_loosely_equal(val, target)
            elif op == ">":
                ok = to_number(val) > to_number(target)
            elif op == "<":
                ok = to_number(val) < to_number(target)
            elif op == ">=":
                ok = to_number(val) >= to_number(target)
            elif op == "<=":
                ok = to_number(val) <= to_number(target)
            elif op == "contains":
                ok = to_js_string(target) in to_js_string(val)
            else:
                ok = False
            if ok:
                out.append(item)
        return out

    if name == "Sort":
        arr = args[0] if len(args) > 0 else None
        if not isinstance(arr, list):
            return arr
        field = to_js_string(args[1]) if len(args) > 1 and args[1] is not None else ""
        direction = to_js_string(args[2]) if len(args) > 2 and args[2] is not None else "asc"
        desc = direction == "desc"

        # Python's list.sort is Timsort (stable)
        # To compare heterogeneous pairs accurately like JS, use a wrapper key or cmp_to_key
        from functools import cmp_to_key

        def _cmp(a: Any, b: Any) -> int:
            va = get_dot_path(a, field) if field else a
            vb = get_dot_path(b, field) if field else b
            if is_numeric_for_sort(va) and is_numeric_for_sort(vb):
                na, nb = to_number(va), to_number(vb)
                res = -1 if na < nb else (1 if na > nb else 0)
            else:
                ka, kb = locale_sort_key(to_js_string(va)), locale_sort_key(to_js_string(vb))
                res = -1 if ka < kb else (1 if ka > kb else 0)
            return -res if desc else res

        return sorted(arr, key=cmp_to_key(_cmp))

    if name == "Round":
        val = args[0] if len(args) > 0 else 0
        decimals = int(to_number(args[1])) if len(args) > 1 and args[1] is not None else 0
        return _map_numeric(val, lambda x: js_round(x, decimals))

    if name == "Abs":
        val = args[0] if len(args) > 0 else 0
        return _map_numeric(val, lambda x: normalize_num(abs(x)))

    if name == "Floor":
        val = args[0] if len(args) > 0 else 0
        return _map_numeric(val, lambda x: int(math.floor(x)) if not math.isinf(x) else 0)

    if name == "Ceil":
        val = args[0] if len(args) > 0 else 0
        return _map_numeric(val, lambda x: int(math.ceil(x)) if not math.isinf(x) else 0)

    return None
