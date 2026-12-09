"""OpenUI message marker protocol (spec/prompt.md §7)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote, unquote

_PREFIX = "]]>openui:"
_MARKER_RE = re.compile(r"^\]\]>openui:([a-z]+)(?:\?(.*))?$")
_RETRY_RE = re.compile(r"([^\n])(?=\]\]>openui:content(?:\?|\r?\n|$))")
_RETRY_CUT_RE = re.compile(r"[^\n](\]\]>[a-z:]*)$")


@dataclass
class ParsedMessage:
    content: str
    context: Any
    attributes: dict[str, str]
    end: bool


def _encode_param(s: str) -> str:
    return quote(s, safe="").replace("%20", "+")


def _decode_param(s: str) -> str:
    try:
        return unquote(s.replace("+", " "))
    except Exception:
        return s


def _read_attributes(query: str = "") -> dict[str, str]:
    out: dict[str, str] = {}
    if not query:
        return out
    for pair in query.split("&"):
        eq = pair.find("=")
        key = _decode_param(pair if eq == -1 else pair[:eq])
        if key:
            out[key] = "" if eq == -1 else _decode_param(pair[eq + 1 :])
    return out


def parse_message(raw: str, *, streaming: bool = False) -> ParsedMessage:
    """Split a stored message into content, context, attributes, and end flag."""
    if "]]>" not in raw:
        nl = raw.rfind("\n")
        last = raw[nl + 1 :]
        held = streaming and last != "" and _PREFIX.startswith(last)
        if held:
            content = raw[: max(nl, 0)].rstrip("\r")
        else:
            content = raw
        return ParsedMessage(content=content, context=None, attributes={}, end=False)

    text = _RETRY_RE.sub(r"\1\n", raw)
    cut = _RETRY_CUT_RE.search(text) if streaming else None
    if cut and (_PREFIX + "content").startswith(cut.group(1)):
        text = text[: cut.start() + 1]

    lines = text.split("\n")
    last = lines[-1]
    held = streaming and last != "" and (last.startswith(_PREFIX) or _PREFIX.startswith(last))
    if held:
        lines.pop()

    sections: list[tuple[str | None, dict[str, str], list[str]]] = [(None, {}, [])]

    def close_last() -> None:
        body = sections[-1][2]
        if body:
            body[-1] = body[-1].rstrip("\r")

    end_at = -1
    for i, line in enumerate(lines):
        m = _MARKER_RE.match(line.rstrip("\r"))
        if not m:
            sections[-1][2].append(line)
            continue
        close_last()
        kind = m.group(1)
        if kind == "end":
            end_at = len(sections) - 1
            if i == len(lines) - 2 and lines[i + 1] == "":
                break
            continue
        sections.append((kind, _read_attributes(m.group(2) or ""), []))

    if held:
        close_last()

    kinds = [s[0] for s in sections]
    win = 0
    for idx in range(len(kinds) - 1, -1, -1):
        if kinds[idx] == "content":
            win = idx
            break

    ctx_idx = -1
    for idx in range(len(kinds) - 1, -1, -1):
        if kinds[idx] == "context":
            ctx_idx = idx
            break

    context: Any = "\n".join(sections[ctx_idx][2]) if ctx_idx > win else None
    if isinstance(context, str):
        try:
            context = json.loads(context)
        except Exception:
            pass

    winner = sections[win]
    end = end_at >= win
    return ParsedMessage(
        content="\n".join(winner[2]),
        context=context,
        attributes=winner[1],
        end=end,
    )


def format_message(
    content: str,
    *,
    context: Any = None,
    attributes: dict[str, str] | None = None,
    end: bool = False,
) -> str:
    """Write a stored message with `]]>openui:` marker lines."""
    query = "&".join(f"{_encode_param(k)}={_encode_param(v)}" for k, v in (attributes or {}).items())
    out = f"{_PREFIX}content{('?' + query) if query else ''}\n{content}"
    if context is not None:
        ctx_str = context if isinstance(context, str) else json.dumps(context)
        out += f"\n{_PREFIX}context\n{ctx_str}"
    if end:
        out += f"\n{_PREFIX}end"
    return out


def strip_markers(raw: str) -> str:
    """Strip all `]]>openui:` marker lines and context sections before sending to a model."""
    return parse_message(raw, streaming=False).content
