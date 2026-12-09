"""Structured field validation rules for OpenUI Lang 1.1 (§5.4)."""

from __future__ import annotations

import math
import re
from typing import Any
from urllib.parse import urlparse

_EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
_JS_PARSE_FLOAT_RE = re.compile(r"^\s*([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)")


def parse_structured_rules(rules: Any) -> dict[str, Any]:
    """Normalize a rules object from schema/props."""
    if not isinstance(rules, dict):
        return {}
    return dict(rules)


def _is_empty_value(v: Any) -> bool:
    if v is None:
        return True
    if v == "":
        return True
    if isinstance(v, list) and len(v) == 0:
        return True
    if isinstance(v, dict) and len(v) == 0:
        return True
    return False


def _js_parse_float(v: Any) -> float | None:
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return None if math.isnan(v) else float(v)
    if isinstance(v, str):
        if not v.strip():
            return None
        m = _JS_PARSE_FLOAT_RE.match(v)
        if not m:
            return None
        try:
            return float(m.group(1))
        except ValueError:
            return None
    return None


def validate_field(value: Any, rules: dict[str, Any] | None) -> str | None:
    """Validate a field value against structured rules. Returns error message or None."""
    if not rules:
        return None

    # 1. required
    if rules.get("required"):
        if _is_empty_value(value):
            return "This field is required"

    # Every rule except required skips empty values (§5.4)
    if _is_empty_value(value):
        return None

    # 2. email
    if rules.get("email"):
        if not isinstance(value, str) or not _EMAIL_RE.match(value):
            return "Invalid email address"

    # 3. url
    if rules.get("url"):
        if not isinstance(value, str):
            return "Invalid URL"
        parsed = urlparse(value.strip())
        if not parsed.scheme or not parsed.netloc:
            return "Invalid URL"

    # 4. numeric
    if rules.get("numeric"):
        if _js_parse_float(value) is None:
            return "Must be a number"

    # 5. minLength
    if "minLength" in rules and rules["minLength"] is not None:
        min_len = int(rules["minLength"])
        length = len(value) if isinstance(value, (str, list, dict)) else len(str(value))
        if length < min_len:
            return f"Must be at least {min_len} characters"

    # 6. maxLength
    if "maxLength" in rules and rules["maxLength"] is not None:
        max_len = int(rules["maxLength"])
        length = len(value) if isinstance(value, (str, list, dict)) else len(str(value))
        if length > max_len:
            return f"Must be at most {max_len} characters"

    # 7. min
    if "min" in rules and rules["min"] is not None:
        num = _js_parse_float(value)
        if num is None or num < float(rules["min"]):
            return f"Must be at least {rules['min']}"

    # 8. max
    if "max" in rules and rules["max"] is not None:
        num = _js_parse_float(value)
        if num is None or num > float(rules["max"]):
            return f"Must be at most {rules['max']}"

    # 9. pattern
    if "pattern" in rules and rules["pattern"]:
        pat = str(rules["pattern"])
        s = value if isinstance(value, str) else str(value)
        try:
            if not re.search(pat, s):
                return "Does not match required pattern"
        except re.error:
            return "Invalid pattern"

    return None
