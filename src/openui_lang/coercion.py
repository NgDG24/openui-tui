"""ECMA-262 coercion and comparison semantics required by OpenUI Lang 1.1."""

from __future__ import annotations

import locale
import math
import re
import unicodedata
from typing import Any

from .types import ElementNode

_NUM_RE = re.compile(r"^[+-]?(?:Infinity|(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)$")


def is_element_node(v: Any) -> bool:
    return isinstance(v, ElementNode) or (isinstance(v, dict) and v.get("type") == "element")


def to_number(v: Any) -> float:
    """ECMA-262 ToNumber, returning 0.0 instead of NaN per OpenUI Lang §3.1."""
    if v is None:
        return 0.0
    if isinstance(v, bool):
        return 1.0 if v else 0.0
    if isinstance(v, (int, float)):
        if math.isnan(v) or math.isinf(v):
            return 0.0 if math.isnan(v) else float(v)
        return float(v)
    if isinstance(v, str):
        s = v.strip()
        if s == "":
            return 0.0
        if s in ("Infinity", "+Infinity"):
            return math.inf
        if s == "-Infinity":
            return -math.inf
        if _NUM_RE.match(s):
            try:
                num = float(s)
                return 0.0 if math.isnan(num) else num
            except ValueError:
                return 0.0
        return 0.0
    return 0.0


def _raw_to_number(v: Any) -> float:
    """ECMA-262 ToNumber returning math.nan when string is not a valid number (for IsLooselyEqual)."""
    if v is None:
        return 0.0
    if isinstance(v, bool):
        return 1.0 if v else 0.0
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        s = v.strip()
        if s == "":
            return 0.0
        if s in ("Infinity", "+Infinity"):
            return math.inf
        if s == "-Infinity":
            return -math.inf
        if _NUM_RE.match(s):
            try:
                return float(s)
            except ValueError:
                return math.nan
        return math.nan
    return math.nan


def to_boolean(v: Any) -> bool:
    """ECMA-262 ToBoolean (§3.1): arrays, objects, and components are truthy."""
    if v is None:
        return False
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return v != 0 and not math.isnan(v)
    if isinstance(v, str):
        return len(v) > 0
    return True


def number_to_string(v: float | int) -> str:
    """Format numbers like JavaScript Number::toString()."""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if math.isnan(v):
        return "NaN"
    if math.isinf(v):
        return "Infinity" if v > 0 else "-Infinity"
    if v == 0.0:
        return "0"
    if v.is_integer() and abs(v) < 1e21:
        return str(int(v))
    return f"{v:.15g}".replace("e+0", "e+").replace("e-0", "e-")


def to_js_string(v: Any) -> str:
    """Convert a runtime value to its JS string representation (null -> '')."""
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return number_to_string(v)
    if isinstance(v, str):
        return v
    if isinstance(v, list):
        return ",".join(to_js_string(x) for x in v)
    return "[object Object]"


def is_loosely_equal(a: Any, b: Any) -> bool:
    """ECMA-262 IsLooselyEqual (==) for OpenUI Lang values."""
    if a is None and b is None:
        return True
    if a is None or b is None:
        return False

    # Booleans -> compare as numbers
    if isinstance(a, bool):
        return is_loosely_equal(1.0 if a else 0.0, b)
    if isinstance(b, bool):
        return is_loosely_equal(a, 1.0 if b else 0.0)

    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        if math.isnan(a) or math.isnan(b):
            return False
        return float(a) == float(b)

    if isinstance(a, str) and isinstance(b, str):
        return a == b

    if isinstance(a, (int, float)) and isinstance(b, str):
        nb = _raw_to_number(b)
        if math.isnan(nb):
            return False
        return float(a) == nb

    if isinstance(a, str) and isinstance(b, (int, float)):
        na = _raw_to_number(a)
        if math.isnan(na):
            return False
        return na == float(b)

    return a is b


def js_round(val: float, decimals: int = 0) -> float | int:
    """JavaScript Math.round semantics (half rounds toward +infinity)."""
    if math.isnan(val) or math.isinf(val):
        return 0
    if decimals <= 0:
        r = math.floor(val + 0.5)
        return int(r)
    factor = 10 ** int(decimals)
    r = math.floor(val * factor + 0.5) / factor
    return int(r) if r.is_integer() else r


def normalize_num(val: float) -> int | float:
    """Return int when float has no fractional part (for clean JSON parity)."""
    if math.isnan(val) or math.isinf(val):
        return 0
    if val == 0.0:
        return 0
    if val.is_integer() and abs(val) < 1e16:
        return int(val)
    return val


def is_numeric_for_sort(v: Any) -> bool:
    if isinstance(v, bool) or v is None:
        return False
    if isinstance(v, (int, float)):
        return not math.isnan(v)
    if isinstance(v, str):
        s = v.strip()
        if not s:
            return False
        return bool(_NUM_RE.match(s))
    return False


def locale_sort_key(s: str) -> tuple[Any, ...]:
    """Case-insensitive-first collation matching JS localeCompare (a < B < b, é < Z)."""
    out = []
    for ch in s:
        decomp = unicodedata.normalize("NFD", ch)
        base = decomp[0] if decomp else ch
        out.append((base.lower(), 0 if ch.islower() else 1, decomp))
    return tuple(out)
