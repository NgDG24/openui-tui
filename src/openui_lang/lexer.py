"""Lexer for OpenUI Lang 1.1 (§1.3)."""

from __future__ import annotations

import json
import math

from .tokens import T, Token

_VALUE_PREV_TOKENS = frozenset(
    {
        T.Num,
        T.Str,
        T.Ident,
        T.Type,
        T.RParen,
        T.RBrack,
        T.TrueLit,
        T.FalseLit,
        T.NullLit,
        T.StateVar,
        T.BuiltinCall,
    }
)


def _is_alpha(c: str) -> bool:
    return ("a" <= c <= "z") or ("A" <= c <= "Z") or c == "_"


def _is_alnum(c: str) -> bool:
    return _is_alpha(c) or ("0" <= c <= "9")


def _is_digit(c: str) -> bool:
    return "0" <= c <= "9"


def tokenize(src: str) -> list[Token]:
    """Tokenize an OpenUI Lang source string into a flat token list. Lexing never fails."""
    tokens: list[Token] = []
    i = 0
    n = len(src)

    while i < n:
        while i < n and src[i] in (" ", "\t", "\r"):
            i += 1
        if i >= n:
            break

        c = src[i]

        if c == "\n":
            tokens.append(Token(T.Newline, start=i))
            i += 1
            continue

        single_map = {
            "(": T.LParen,
            ")": T.RParen,
            "[": T.LBrack,
            "]": T.RBrack,
            "{": T.LBrace,
            "}": T.RBrace,
            ",": T.Comma,
            ":": T.Colon,
            ".": T.Dot,
            "?": T.Question,
            "+": T.Plus,
            "*": T.Star,
            "%": T.Percent,
        }
        if c in single_map:
            tokens.append(Token(single_map[c], start=i))
            i += 1
            continue

        if c == "=":
            if i + 1 < n and src[i + 1] == "=":
                tokens.append(Token(T.EqEq, start=i))
                i += 2
            else:
                tokens.append(Token(T.Equals, start=i))
                i += 1
            continue

        if c == "!":
            if i + 1 < n and src[i + 1] == "=":
                tokens.append(Token(T.NotEq, start=i))
                i += 2
            else:
                tokens.append(Token(T.Not, start=i))
                i += 1
            continue

        if c == ">":
            if i + 1 < n and src[i + 1] == "=":
                tokens.append(Token(T.GreaterEq, start=i))
                i += 2
            else:
                tokens.append(Token(T.Greater, start=i))
                i += 1
            continue

        if c == "<":
            if i + 1 < n and src[i + 1] == "=":
                tokens.append(Token(T.LessEq, start=i))
                i += 2
            else:
                tokens.append(Token(T.Less, start=i))
                i += 1
            continue

        if c == "&":
            tokens.append(Token(T.And, start=i))
            i += 2 if (i + 1 < n and src[i + 1] == "&") else 1
            continue

        if c == "|":
            tokens.append(Token(T.Or, start=i))
            i += 2 if (i + 1 < n and src[i + 1] == "|") else 1
            continue

        if c == "#" or (c == "/" and i + 1 < n and src[i + 1] == "/"):
            while i < n and src[i] != "\n":
                i += 1
            continue

        if c == "/":
            tokens.append(Token(T.Slash, start=i))
            i += 1
            continue

        if c == '"':
            start = i
            i += 1
            is_closed = False
            while i < n:
                if src[i] == "\\":
                    i += 2
                elif src[i] == '"':
                    i += 1
                    is_closed = True
                    break
                else:
                    i += 1
            raw_str = src[start:i]
            try:
                valid_json = raw_str if is_closed else raw_str + '"'
                # Allow raw newlines inside JSON string by escaping them for json.loads
                escaped = valid_json.replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t")
                val = json.loads(escaped)
                tokens.append(Token(T.Str, val, start=start))
            except Exception:
                stripped = raw_str[1:-1] if (is_closed and len(raw_str) >= 2) else raw_str[1:]
                tokens.append(Token(T.Str, stripped, start=start))
            continue

        if c == "'":
            start = i
            i += 1
            chars: list[str] = []
            while i < n:
                if src[i] == "\\":
                    i += 1
                    if i < n:
                        esc = src[i]
                        if esc == "'":
                            chars.append("'")
                        elif esc == "\\":
                            chars.append("\\")
                        elif esc == "n":
                            chars.append("\n")
                        elif esc == "t":
                            chars.append("\t")
                        else:
                            chars.append(esc)
                        i += 1
                elif src[i] == "'":
                    i += 1
                    break
                else:
                    chars.append(src[i])
                    i += 1
            tokens.append(Token(T.Str, "".join(chars), start=start))
            continue

        if c == "-":
            prev = tokens[-1] if tokens else None
            after_value = prev is not None and prev.t in _VALUE_PREV_TOKENS
            if not after_value and i + 1 < n and _is_digit(src[i + 1]):
                pass  # fall through to number literal
            else:
                tokens.append(Token(T.Minus, start=i))
                i += 1
                continue

        if _is_digit(c) or (c == "-" and i + 1 < n and _is_digit(src[i + 1])):
            start = i
            if src[i] == "-":
                i += 1
            while i < n and _is_digit(src[i]):
                i += 1
            if i < n and src[i] == "." and i + 1 < n and _is_digit(src[i + 1]):
                i += 1
                while i < n and _is_digit(src[i]):
                    i += 1
            if i < n and src[i] in ("e", "E"):
                i += 1
                if i < n and src[i] in ("+", "-"):
                    i += 1
                while i < n and _is_digit(src[i]):
                    i += 1
            raw_num = src[start:i]
            try:
                fval = float(raw_num)
                num_val: int | float = int(fval) if (fval.is_integer() and "." not in raw_num and "e" not in raw_num.lower() and abs(fval) < 1e16) else fval
            except ValueError:
                num_val = math.nan
            tokens.append(Token(T.Num, num_val, start=start))
            continue

        if c == "$" and i + 1 < n and _is_alpha(src[i + 1]):
            start = i
            i += 1
            while i < n and _is_alnum(src[i]):
                i += 1
            tokens.append(Token(T.StateVar, src[start:i], start=start))
            continue

        if _is_alpha(c):
            start = i
            while i < n and _is_alnum(src[i]):
                i += 1
            word = src[start:i]
            if word == "true":
                tokens.append(Token(T.TrueLit, True, start=start))
            elif word == "false":
                tokens.append(Token(T.FalseLit, False, start=start))
            elif word == "null":
                tokens.append(Token(T.NullLit, None, start=start))
            elif "A" <= c <= "Z":
                tokens.append(Token(T.Type, word, start=start))
            else:
                tokens.append(Token(T.Ident, word, start=start))
            continue

        if c == "@" and i + 1 < n and _is_alpha(src[i + 1]):
            i += 1
            start = i
            while i < n and _is_alnum(src[i]):
                i += 1
            tokens.append(Token(T.BuiltinCall, src[start:i], start=start))
            continue

        i += 1

    tokens.append(Token(T.EOF, start=n))
    return tokens
