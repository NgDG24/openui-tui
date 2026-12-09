"""Token definitions for OpenUI Lang 1.1."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum, auto
from typing import Any


class T(Enum):
    Ident = auto()
    Type = auto()
    StateVar = auto()
    BuiltinCall = auto()
    Str = auto()
    Num = auto()
    TrueLit = auto()
    FalseLit = auto()
    NullLit = auto()
    Equals = auto()
    EqEq = auto()
    NotEq = auto()
    Not = auto()
    Greater = auto()
    GreaterEq = auto()
    Less = auto()
    LessEq = auto()
    And = auto()
    Or = auto()
    Plus = auto()
    Minus = auto()
    Star = auto()
    Slash = auto()
    Percent = auto()
    Question = auto()
    Colon = auto()
    Dot = auto()
    Comma = auto()
    LParen = auto()
    RParen = auto()
    LBrack = auto()
    RBrack = auto()
    LBrace = auto()
    RBrace = auto()
    Newline = auto()
    EOF = auto()


@dataclass
class Token:
    t: T
    v: Any = None
    start: int = 0
