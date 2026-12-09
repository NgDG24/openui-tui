"""Core types, AST nodes, and error structures for OpenUI Lang 1.1."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Literal, TypedDict

ErrorCode = Literal[
    "unknown-component",
    "missing-required",
    "null-required",
    "type-mismatch",
    "excess-args",
    "inline-reserved",
    "unknown-function",
    "query-cycle",
    "no-root",
    "parse-failed",
    "parse-exception",
    "runtime-error",
    "render-error",
    "tool-not-found",
    "tool-error",
    "mcp-error",
]


@dataclass
class OpenUIError:
    source: Literal["parser", "runtime", "query", "mutation"]
    code: str
    message: str
    statement_id: str | None = None
    component: str | None = None
    path: str | None = None
    hint: str | None = None
    severity: Literal["warning"] | None = None
    tool_name: str | None = None

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "source": self.source,
            "code": self.code,
            "message": self.message,
        }
        if self.statement_id is not None:
            d["statementId"] = self.statement_id
        if self.component is not None:
            d["component"] = self.component
        if self.path:
            d["path"] = self.path
        if self.hint is not None:
            d["hint"] = self.hint
        if self.severity is not None:
            d["severity"] = self.severity
        if self.tool_name is not None:
            d["toolName"] = self.tool_name
        return d


# ─── AST Nodes ───────────────────────────────────────────────────────────────


@dataclass
class ASTNode:
    k: str


@dataclass
class StrNode(ASTNode):
    v: str
    k: str = field(default="Str", init=False)


@dataclass
class NumNode(ASTNode):
    v: float | int
    k: str = field(default="Num", init=False)


@dataclass
class BoolNode(ASTNode):
    v: bool
    k: str = field(default="Bool", init=False)


@dataclass
class NullNode(ASTNode):
    k: str = field(default="Null", init=False)


@dataclass
class RefNode(ASTNode):
    n: str
    k: str = field(default="Ref", init=False)


@dataclass
class StateRefNode(ASTNode):
    n: str
    k: str = field(default="StateRef", init=False)


@dataclass
class RuntimeRefNode(ASTNode):
    n: str
    ref_type: Literal["query", "mutation"]
    k: str = field(default="RuntimeRef", init=False)


@dataclass
class ArrNode(ASTNode):
    items: list[Any]
    k: str = field(default="Arr", init=False)


@dataclass
class ObjNode(ASTNode):
    entries: list[tuple[str, Any]]
    k: str = field(default="Obj", init=False)


@dataclass
class CompNode(ASTNode):
    name: str
    args: list[Any]
    is_builtin: bool = False
    k: str = field(default="Comp", init=False)


@dataclass
class MemberNode(ASTNode):
    obj: Any
    prop: str
    k: str = field(default="Member", init=False)


@dataclass
class IndexNode(ASTNode):
    obj: Any
    idx: Any
    k: str = field(default="Index", init=False)


@dataclass
class UnaryNode(ASTNode):
    op: Literal["!", "-"]
    operand: Any
    k: str = field(default="Unary", init=False)


@dataclass
class BinOpNode(ASTNode):
    op: str
    left: Any
    right: Any
    k: str = field(default="BinOp", init=False)


@dataclass
class TernaryNode(ASTNode):
    cond: Any
    then_branch: Any
    else_branch: Any
    k: str = field(default="Ternary", init=False)


@dataclass
class AssignNode(ASTNode):
    target: str
    value: Any
    k: str = field(default="Assign", init=False)


@dataclass
class UnresolvedRefNode(ASTNode):
    n: str
    k: str = field(default="UnresolvedRef", init=False)


# ─── Materialized Runtime Values ─────────────────────────────────────────────


@dataclass
class ReactiveBinding:
    target: str
    value_ast: Any = None
    __reactive: Literal["assign"] = "assign"


@dataclass
class ActionStep:
    type: str  # continue_conversation, open_url, set, reset, run, custom
    message: str = ""
    context: Any = None
    url: str = ""
    target: str = ""
    targets: list[str] = field(default_factory=list)
    value_ast: Any = None
    statement_id: str = ""
    name: str = ""
    params: dict[str, Any] = field(default_factory=dict)


@dataclass
class ActionPlan:
    steps: list[ActionStep] = field(default_factory=list)


@dataclass
class ElementNode:
    type_name: str
    props: dict[str, Any]
    statement_id: str | None = None
    partial: bool = False
    type: Literal["element"] = "element"


# ─── Statements & Parse Result ───────────────────────────────────────────────


@dataclass
class QueryStatementInfo:
    statement_id: str
    tool_ast: Any
    args_ast: Any
    defaults_ast: Any
    refresh_ast: Any
    deps: list[str] | None = None
    wait_for: list[str] | None = None
    complete: bool = True


@dataclass
class MutationStatementInfo:
    statement_id: str
    tool_ast: Any
    args_ast: Any


@dataclass
class ParseMeta:
    incomplete: bool = False
    unresolved: list[str] = field(default_factory=list)
    orphaned: list[str] = field(default_factory=list)
    statement_count: int = 0
    errors: list[OpenUIError] = field(default_factory=list)


@dataclass
class ParseResult:
    root: ElementNode | Any | None = None
    meta: ParseMeta = field(default_factory=ParseMeta)
    state_declarations: dict[str, Any] = field(default_factory=dict)
    query_statements: list[QueryStatementInfo] = field(default_factory=list)
    mutation_statements: list[MutationStatementInfo] = field(default_factory=list)
    statements: dict[str, Any] = field(default_factory=dict)
    statement_order: list[str] = field(default_factory=list)


# ─── Host Action Events & Tool Providers ─────────────────────────────────────


class ActionEvent(TypedDict, total=False):
    type: str
    humanFriendlyMessage: str
    params: dict[str, Any]
    formName: str
    formState: dict[str, Any]


ToolFunc = Callable[[dict[str, Any]], Any | Awaitable[Any]]
ToolProvider = dict[str, ToolFunc] | Callable[[str, dict[str, Any]], Any | Awaitable[Any]]
