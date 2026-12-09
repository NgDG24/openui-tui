"""Source text preparation: fence extraction, comment stripping, and trimming (§1.2)."""

from __future__ import annotations

import re

from .message import parse_message

_STMT_START_RE = re.compile(r"^\s*\$?[a-zA-Z_][a-zA-Z0-9_]*\s*=(?!=)")
_FENCE_OPEN_RE = re.compile(r"^```([a-zA-Z0-9_-]*)(.*)$")


def _scan_double_quotes(line: str, in_dquote: bool) -> bool:
    """Advance double-quote state across one line (single-quoted strings do not shield fences)."""
    i = 0
    n = len(line)
    while i < n:
        c = line[i]
        if in_dquote:
            if c == "\\":
                i += 2
                continue
            if c == '"':
                in_dquote = False
        else:
            if c == '"':
                in_dquote = True
            elif c == "'":
                # Skip single-quoted string so a `"` inside `'...'` doesn't open a dquote
                i += 1
                while i < n:
                    if line[i] == "\\":
                        i += 2
                        continue
                    if line[i] == "'":
                        break
                    i += 1
            elif c == "#" or (c == "/" and i + 1 < n and line[i + 1] == "/"):
                break
        i += 1
    return in_dquote


def _first_code_line_is_stmt(lines: list[str]) -> bool:
    for ln in lines:
        s = ln.strip()
        if not s or s.startswith("//") or s.startswith("#"):
            continue
        return bool(_STMT_START_RE.match(ln))
    return False


def extract_fences(text: str) -> str:
    """Extract OpenUI Lang program from markdown fences per §1.2."""
    lines = text.split("\n")
    blocks: list[tuple[str, list[str]]] = []
    outside: list[str] = []

    in_block = False
    cur_tag = ""
    cur_lines: list[str] = []
    in_dquote = False

    for raw_line in lines:
        line = raw_line.rstrip("\r")
        stripped = line.lstrip()

        if not in_dquote and stripped.startswith("```"):
            # Inline triple backticks that close on the same line are NOT a fence
            rest_after_open = stripped[3:]
            if "```" in rest_after_open:
                if in_block:
                    cur_lines.append(line)
                    in_dquote = _scan_double_quotes(line, in_dquote)
                else:
                    outside.append(line)
                    if _STMT_START_RE.match(line):
                        in_dquote = _scan_double_quotes(line, in_dquote)
                continue

            if not in_block:
                m = _FENCE_OPEN_RE.match(stripped)
                cur_tag = (m.group(1) if m else "").lower()
                tail = (m.group(2) if m else "").strip()
                in_block = True
                cur_lines = []
                if tail:
                    cur_lines.append(tail)
                    in_dquote = _scan_double_quotes(tail, False)
            else:
                # Closing fence
                blocks.append((cur_tag, cur_lines))
                in_block = False
                cur_tag = ""
                cur_lines = []
                in_dquote = False
            continue

        if in_block:
            cur_lines.append(line)
            in_dquote = _scan_double_quotes(line, in_dquote)
        else:
            outside.append(line)
            if in_dquote or _STMT_START_RE.match(line):
                in_dquote = _scan_double_quotes(line, in_dquote)

    if in_block:
        blocks.append((cur_tag, cur_lines))

    if not blocks:
        return "\n".join(outside)

    kept_blocks: list[list[str]] = []
    any_block_is_program = False
    for tag, blines in blocks:
        if tag == "openui-js":
            continue
        if _first_code_line_is_stmt(blines):
            any_block_is_program = True
            kept_blocks.append(blines)
        elif any_block_is_program:
            # Subsequent non-openui-js blocks if any? Only include blocks that start with statement
            # or if a block is a continuation. Check spec: "If a block's first code line, after
            # comment lines, starts a statement, the program is every block joined with newlines"
            kept_blocks.append(blines)

    if any_block_is_program:
        return "\n".join("\n".join(b) for b in kept_blocks)

    outside_text = "\n".join(outside)
    for ln in outside:
        if _STMT_START_RE.match(ln):
            return outside_text

    # Fallback: join non-openui-js blocks
    non_js = ["\n".join(blines) for tag, blines in blocks if tag != "openui-js"]
    return "\n".join(non_js) if non_js else outside_text


def strip_comments(text: str) -> str:
    """Strip `//` and `#` line comments outside of single/double-quoted strings (§1.2)."""
    out: list[str] = []
    i = 0
    n = len(text)
    in_str: str | None = None

    while i < n:
        c = text[i]
        if in_str is not None:
            out.append(c)
            if c == "\\":
                if i + 1 < n:
                    out.append(text[i + 1])
                    i += 2
                    continue
            elif c == in_str:
                in_str = None
            i += 1
            continue

        if c in ('"', "'"):
            in_str = c
            out.append(c)
            i += 1
            continue

        if c == "#" or (c == "/" and i + 1 < n and text[i + 1] == "/"):
            while i < n and text[i] != "\n":
                i += 1
            continue

        out.append(c)
        i += 1

    return "".join(out)


def prepare_source(text: str) -> str:
    """Prepare raw OpenUI Lang source text: strip markers, extract fences, strip comments, trim."""
    content = parse_message(text, streaming=False).content
    extracted = extract_fences(content)
    no_comments = strip_comments(extracted)
    return no_comments.strip()
