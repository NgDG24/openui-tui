"""Pratt precedence expression parser for OpenUI Lang 1.1 (§1.5–1.6)."""

from __future__ import annotations

from .tokens import T, Token
from .types import (
    ArrNode,
    AssignNode,
    ASTNode,
    BinOpNode,
    BoolNode,
    CompNode,
    IndexNode,
    MemberNode,
    NullNode,
    NumNode,
    ObjNode,
    RefNode,
    StateRefNode,
    StrNode,
    TernaryNode,
    UnaryNode,
)

BUILTIN_NAMES = frozenset(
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
        "Set",
        "Reset",
        "Run",
        "ToAssistant",
        "OpenUrl",
        "Action",
    }
)

RESERVED_CALLS = frozenset({"Query", "Mutation", "Action"})

PREC_TERNARY = 1
PREC_OR = 2
PREC_AND = 3
PREC_EQ = 4
PREC_CMP = 5
PREC_ADD = 6
PREC_MUL = 7
PREC_UNARY = 8
PREC_MEMBER = 9

_INFIX_PREC = {
    T.Question: PREC_TERNARY,
    T.Or: PREC_OR,
    T.And: PREC_AND,
    T.EqEq: PREC_EQ,
    T.NotEq: PREC_EQ,
    T.Greater: PREC_CMP,
    T.Less: PREC_CMP,
    T.GreaterEq: PREC_CMP,
    T.LessEq: PREC_CMP,
    T.Plus: PREC_ADD,
    T.Minus: PREC_ADD,
    T.Star: PREC_MUL,
    T.Slash: PREC_MUL,
    T.Percent: PREC_MUL,
    T.Dot: PREC_MEMBER,
    T.LBrack: PREC_MEMBER,
}

_BINOP_SYM = {
    T.Plus: "+",
    T.Minus: "-",
    T.Star: "*",
    T.Slash: "/",
    T.Percent: "%",
    T.EqEq: "==",
    T.NotEq: "!=",
    T.Greater: ">",
    T.Less: "<",
    T.GreaterEq: ">=",
    T.LessEq: "<=",
    T.And: "&&",
    T.Or: "||",
}


def parse_expression(tokens: list[Token]) -> ASTNode:
    """Parse a statement's token list into an ASTNode."""
    pos = 0
    n = len(tokens)
    eof = Token(T.EOF)

    def cur() -> Token:
        return tokens[pos] if pos < n else eof

    def adv() -> Token:
        nonlocal pos
        tok = cur()
        pos += 1
        return tok

    def eat(kind: T) -> None:
        nonlocal pos
        if cur().t == kind:
            pos += 1

    def parse_expr(min_prec: int = 0) -> ASTNode:
        left = parse_prefix()
        while _INFIX_PREC.get(cur().t, 0) > min_prec:
            left = parse_infix(left)
        return left

    def parse_comp(*, is_at_call: bool = False) -> CompNode:
        name = str(cur().v)
        adv()
        eat(T.LParen)
        args: list[ASTNode] = []
        while cur().t not in (T.RParen, T.EOF):
            args.append(parse_expr(0))
            if cur().t == T.Comma:
                adv()
        eat(T.RParen)
        return CompNode(name=name, args=args, is_builtin=is_at_call)

    def parse_arr() -> ArrNode:
        adv()  # [
        items: list[ASTNode] = []
        while cur().t not in (T.RBrack, T.EOF):
            items.append(parse_expr(0))
            if cur().t == T.Comma:
                adv()
        eat(T.RBrack)
        return ArrNode(items=items)

    def parse_obj() -> ObjNode:
        adv()  # {
        entries: list[tuple[str, ASTNode]] = []
        while cur().t not in (T.RBrace, T.EOF):
            kt = cur()
            if kt.t in (T.Ident, T.Type, T.Str, T.Num):
                key = str(kt.v)
                adv()
            elif kt.t == T.StateVar:
                key = str(kt.v).lstrip("$")
                adv()
            else:
                key = "?"
                adv()
            eat(T.Colon)
            val = parse_expr(0)
            entries.append((key, val))
            if cur().t == T.Comma:
                adv()
        eat(T.RBrace)
        return ObjNode(entries=entries)

    def parse_prefix() -> ASTNode:
        tok = cur()
        if tok.t == T.Str:
            adv()
            return StrNode(v=str(tok.v))
        if tok.t == T.Num:
            adv()
            return NumNode(v=tok.v)
        if tok.t == T.TrueLit:
            adv()
            return BoolNode(v=True)
        if tok.t == T.FalseLit:
            adv()
            return BoolNode(v=False)
        if tok.t == T.NullLit:
            adv()
            return NullNode()
        if tok.t == T.LBrack:
            return parse_arr()
        if tok.t == T.LBrace:
            return parse_obj()
        if tok.t == T.StateVar:
            name = str(tok.v)
            adv()
            if cur().t == T.Equals:
                adv()
                return AssignNode(target=name, value=parse_expr(0))
            return StateRefNode(n=name)
        if tok.t == T.Type:
            name = str(tok.v)
            next_t = tokens[pos + 1].t if pos + 1 < n else T.EOF
            if next_t == T.LParen and (name not in BUILTIN_NAMES or name == "Action"):
                return parse_comp(is_at_call=(name == "Action"))
            adv()
            return RefNode(n=name)
        if tok.t == T.BuiltinCall:
            next_t = tokens[pos + 1].t if pos + 1 < n else T.EOF
            if next_t == T.LParen:
                return parse_comp(is_at_call=True)
            adv()
            return RefNode(n=str(tok.v))
        if tok.t == T.Ident:
            adv()
            return RefNode(n=str(tok.v))
        if tok.t == T.Not:
            adv()
            return UnaryNode(op="!", operand=parse_expr(PREC_UNARY))
        if tok.t == T.Minus:
            adv()
            return UnaryNode(op="-", operand=parse_expr(PREC_UNARY))
        if tok.t == T.LParen:
            adv()
            inner = parse_expr(0)
            eat(T.RParen)
            return inner
        adv()
        return NullNode()

    def parse_infix(left: ASTNode) -> ASTNode:
        tok = cur()
        if tok.t in _BINOP_SYM:
            sym = _BINOP_SYM[tok.t]
            prec = _INFIX_PREC[tok.t]
            adv()
            return BinOpNode(op=sym, left=left, right=parse_expr(prec))
        if tok.t == T.Question:
            adv()
            then_b = parse_expr(0)
            eat(T.Colon)
            else_b = parse_expr(0)
            return TernaryNode(cond=left, then_branch=then_b, else_branch=else_b)
        if tok.t == T.Dot:
            adv()
            ft = cur()
            if ft.t in (T.Ident, T.Type, T.Str, T.Num):
                field_name = str(ft.v)
                adv()
            elif ft.t == T.StateVar:
                field_name = str(ft.v).lstrip("$")
                adv()
            else:
                field_name = "?"
                adv()
            return MemberNode(obj=left, prop=field_name)
        if tok.t == T.LBrack:
            adv()
            idx = parse_expr(0)
            eat(T.RBrack)
            return IndexNode(obj=left, idx=idx)
        return left

    return parse_expr(0)
