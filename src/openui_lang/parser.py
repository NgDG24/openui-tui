"""Schema-aware parser, materializer, and StreamingParser for OpenUI Lang 1.1."""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from typing import Any

from .builtins import BUILTIN_ACTIONS, BUILTIN_FUNCTIONS, eval_builtin
from .coercion import is_element_node
from .expressions import RESERVED_CALLS, parse_expression
from .lexer import tokenize
from .library import Library
from .message import parse_message
from .preprocess import extract_fences, prepare_source, strip_comments
from .statements import RawStmt, auto_close, split_statements
from .tokens import T
from .types import (
    ArrNode,
    AssignNode,
    ASTNode,
    BinOpNode,
    BoolNode,
    CompNode,
    ElementNode,
    IndexNode,
    MemberNode,
    MutationStatementInfo,
    NullNode,
    NumNode,
    ObjNode,
    OpenUIError,
    ParseMeta,
    ParseResult,
    QueryStatementInfo,
    RefNode,
    RuntimeRefNode,
    StateRefNode,
    StrNode,
    TernaryNode,
    UnaryNode,
    UnresolvedRefNode,
)

_INVALID = object()
_OMIT = object()


def _is_runtime_expr(node: Any) -> bool:
    return isinstance(
        node,
        (
            StateRefNode,
            RuntimeRefNode,
            BinOpNode,
            UnaryNode,
            TernaryNode,
            MemberNode,
            IndexNode,
            AssignNode,
            UnresolvedRefNode,
        ),
    )


def _walk_ast(node: Any, fn: Any) -> None:
    if not isinstance(node, ASTNode):
        return
    fn(node)
    if isinstance(node, ArrNode):
        for item in node.items:
            _walk_ast(item, fn)
    elif isinstance(node, ObjNode):
        for _, v in node.entries:
            _walk_ast(v, fn)
    elif isinstance(node, CompNode):
        for a in node.args:
            _walk_ast(a, fn)
    elif isinstance(node, (MemberNode,)):
        _walk_ast(node.obj, fn)
    elif isinstance(node, IndexNode):
        _walk_ast(node.obj, fn)
        _walk_ast(node.idx, fn)
    elif isinstance(node, UnaryNode):
        _walk_ast(node.operand, fn)
    elif isinstance(node, BinOpNode):
        _walk_ast(node.left, fn)
        _walk_ast(node.right, fn)
    elif isinstance(node, TernaryNode):
        _walk_ast(node.cond, fn)
        _walk_ast(node.then_branch, fn)
        _walk_ast(node.else_branch, fn)
    elif isinstance(node, AssignNode):
        _walk_ast(node.value, fn)


def _walk_any(val: Any, fn: Any) -> None:
    if isinstance(val, ASTNode):
        _walk_ast(val, fn)
    elif isinstance(val, list):
        for x in val:
            _walk_any(x, fn)
    elif isinstance(val, dict):
        for x in val.values():
            _walk_any(x, fn)
    elif isinstance(val, ElementNode):
        for x in val.props.values():
            _walk_any(x, fn)


def _collect_state_refs(node: Any) -> list[str]:
    refs: list[str] = []
    seen: set[str] = set()

    def _visit(cur: ASTNode) -> None:
        if isinstance(cur, StateRefNode) and cur.n not in seen:
            seen.add(cur.n)
            refs.append(cur.n)

    _walk_any(node, _visit)
    return refs


def _collect_query_reads(nodes: list[Any]) -> list[str]:
    reads: list[str] = []
    seen: set[str] = set()

    def _visit(cur: ASTNode) -> None:
        if isinstance(cur, RuntimeRefNode) and cur.ref_type == "query" and cur.n not in seen:
            seen.add(cur.n)
            reads.append(cur.n)

    for n in nodes:
        if n is not None:
            _walk_any(n, _visit)
    return reads


def _literal_value(node: Any) -> tuple[bool, Any]:
    if isinstance(node, StrNode):
        return True, node.v
    if isinstance(node, NumNode):
        return True, node.v
    if isinstance(node, BoolNode):
        return True, node.v
    if isinstance(node, NullNode):
        return True, None
    if isinstance(node, ArrNode):
        items: list[Any] = []
        for el in node.items:
            ok, v = _literal_value(el)
            if not ok:
                return False, None
            items.append(v)
        return True, items
    if isinstance(node, ObjNode):
        obj: dict[str, Any] = {}
        for k, val_node in node.entries:
            ok, v = _literal_value(val_node)
            if not ok:
                return False, None
            obj[k] = v
        return True, obj
    return False, None


def _to_literal_ast(val: Any) -> ASTNode:
    if val is None:
        return NullNode()
    if isinstance(val, bool):
        return BoolNode(v=val)
    if isinstance(val, (int, float)):
        return NumNode(v=val)
    if isinstance(val, str):
        return StrNode(v=val)
    if isinstance(val, list):
        return ArrNode(items=[_to_literal_ast(x) for x in val])
    if isinstance(val, dict):
        return ObjNode(entries=[(k, _to_literal_ast(v)) for k, v in val.items()])
    return NullNode()


def _only_builtin_functions(node: Any) -> bool:
    ok = True

    def _visit(cur: ASTNode) -> None:
        nonlocal ok
        if isinstance(cur, CompNode):
            if cur.name not in BUILTIN_FUNCTIONS:
                ok = False

    _walk_any(node, _visit)
    return ok


def _eval_state_default(val: Any, declared: dict[str, Any]) -> Any:
    if isinstance(val, ASTNode):
        if not _only_builtin_functions(val):
            return None
        from .evaluator import EvaluationContext, evaluate

        ctx = EvaluationContext(
            get_state=lambda name: declared.get(name, None),
            resolve_ref=lambda name: None,
        )
        return evaluate(val, ctx)
    if isinstance(val, list):
        return [_eval_state_default(x, declared) for x in val]
    if isinstance(val, dict) and not is_element_node(val):
        return {k: _eval_state_default(v, declared) for k, v in val.items()}
    return val


@dataclass
class _ParamDef:
    name: str
    required: bool
    default_value: Any
    has_default: bool
    schema: dict[str, Any] | None


def _extract_params(obj_schema: dict[str, Any] | None) -> list[_ParamDef]:
    if not isinstance(obj_schema, dict):
        return []
    props = obj_schema.get("properties")
    if not isinstance(props, dict):
        return []
    req_set = set(obj_schema.get("required") or [])
    out: list[_ParamDef] = []
    for k, s in props.items():
        has_def = isinstance(s, dict) and "default" in s
        def_val = s["default"] if has_def else None
        out.append(
            _ParamDef(
                name=k,
                required=(k in req_set),
                default_value=def_val,
                has_default=has_def,
                schema=s if isinstance(s, dict) else None,
            )
        )
    return out


def _get_type_hint(s: dict[str, Any] | None) -> str | None:
    if not isinstance(s, dict):
        return None
    if isinstance(s.get("$ref"), str):
        return s["$ref"].split("/")[-1]
    if isinstance(s.get("enum"), list):
        return "|".join(json.dumps(v) for v in s["enum"])
    if "const" in s:
        return json.dumps(s["const"])
    tp = s.get("type")
    if tp == "integer":
        return "number"
    return str(tp) if isinstance(tp, str) else None


def _build_params_signature(name: str, params: list[_ParamDef]) -> str:
    parts: list[str] = []
    for p in params:
        t = _get_type_hint(p.schema)
        marked = f"{p.name}*" if p.required else p.name
        parts.append(f"{marked}: {t}" if t else marked)
    return f"{name}({', '.join(parts)})"


def _js_type(v: Any) -> str:
    if v is None:
        return "object"
    if isinstance(v, bool):
        return "boolean"
    if isinstance(v, (int, float)):
        return "number"
    if isinstance(v, str):
        return "string"
    if isinstance(v, list):
        return "array"
    return "object"


def _is_composite_schema(s: dict[str, Any]) -> bool:
    return "$ref" in s or "anyOf" in s or "oneOf" in s or "allOf" in s


def _slot_ref_names(s: dict[str, Any]) -> list[str | None]:
    opts = s.get("anyOf") or s.get("oneOf") or [s]
    out: list[str | None] = []
    for o in opts:
        if isinstance(o, dict) and isinstance(o.get("$ref"), str):
            out.append(o["$ref"].split("/")[-1])
        else:
            out.append(None)
    return out


@dataclass
class _MatCtx:
    syms: dict[str, ASTNode]
    cat: dict[str, list[_ParamDef]]
    func_defs: dict[str, list[_ParamDef]]
    action_defs: dict[str, list[_ParamDef]]
    partial: bool
    errors: list[OpenUIError] = field(default_factory=list)
    unres: list[str] = field(default_factory=list)
    unreached: set[str] = field(default_factory=set)
    visited: set[str] = field(default_factory=set)
    memo: dict[str, Any] = field(default_factory=dict)
    current_stmt_id: str | None = None

    def push_error(
        self,
        *,
        code: str,
        component: str,
        path: str,
        message: str,
        hint: str | None = None,
        severity: str | None = None,
    ) -> None:
        self.errors.append(
            OpenUIError(
                source="parser",
                code=code,
                message=message,
                statement_id=self.current_stmt_id,
                component=component,
                path=path or None,
                hint=hint,
                severity=severity,  # type: ignore[arg-type]
            )
        )


def _is_only_component_slot(s: dict[str, Any], ctx: _MatCtx) -> bool:
    names = _slot_ref_names(s)
    return len(names) > 0 and all(n is not None and n in ctx.cat for n in names)


def _resolve_invalid(required: bool, has_default: bool, default_val: Any) -> Any:
    if has_default:
        return copy.deepcopy(default_val)
    return _INVALID if required else _OMIT


def _validate_schema_value(
    value: Any,
    schema: Any,
    component: str,
    path: str,
    ctx: _MatCtx,
) -> Any:
    if not isinstance(schema, dict):
        return value
    if value is None:
        return value
    if isinstance(value, ASTNode):
        return value
    if isinstance(value, ElementNode):
        if _is_composite_schema(schema):
            return value
        if isinstance(schema.get("type"), str) or isinstance(schema.get("enum"), list) or "const" in schema:
            expected = schema["type"] if isinstance(schema.get("type"), str) else "a literal value"
            ctx.push_error(
                code="type-mismatch",
                component=component,
                path=path,
                message=f'field "{path}" expects {expected} but got component "{value.type_name}"',
            )
            return _INVALID
        return value

    if _is_composite_schema(schema):
        if not _is_only_component_slot(schema, ctx):
            return value
        expected = " | ".join(str(n) for n in _slot_ref_names(schema))
        actual = "array" if isinstance(value, list) else ("plain object" if isinstance(value, dict) else _js_type(value))
        ctx.push_error(
            code="type-mismatch",
            component=component,
            path=path,
            message=f'field "{path}" expects {expected} but got {actual}',
        )
        return _INVALID

    tp = schema.get("type")
    if tp == "object":
        if not isinstance(value, dict):
            ctx.push_error(
                code="type-mismatch",
                component=component,
                path=path,
                message=f'field "{path}" expects object but got {_js_type(value)}',
            )
            return _INVALID
        props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
        req = list(schema.get("required") or [])
        out: dict[str, Any] | None = None
        invalid = False
        if not ctx.partial:
            for key in req:
                present = key in value
                if not present or value[key] is None:
                    sub = props.get(key)
                    if isinstance(sub, dict) and "default" in sub:
                        if out is None:
                            out = dict(value)
                        out[key] = copy.deepcopy(sub["default"])
                        continue
                    code = "null-required" if present else "missing-required"
                    msg = (
                        f'required field "{path}/{key}" cannot be null'
                        if present
                        else f'missing required field "{path}/{key}"'
                    )
                    ctx.push_error(code=code, component=component, path=f"{path}/{key}", message=msg)
                    invalid = True

        for key, sub in props.items():
            if key not in value:
                continue
            nxt = _validate_schema_value(value[key], sub, component, f"{path}/{key}", ctx)
            if nxt is _INVALID:
                has_def = isinstance(sub, dict) and "default" in sub
                def_v = sub["default"] if has_def else None
                nxt = _resolve_invalid(key in req, has_def, def_v)
                if nxt is _INVALID:
                    invalid = True
                    continue
            if nxt is not value[key]:
                if out is None:
                    out = dict(value)
                if nxt is _OMIT:
                    out.pop(key, None)
                else:
                    out[key] = nxt
        return _INVALID if invalid else (out if out is not None else value)

    if tp == "array":
        if not isinstance(value, list):
            ctx.push_error(
                code="type-mismatch",
                component=component,
                path=path,
                message=f'field "{path}" expects array but got {_js_type(value)}',
            )
            return _INVALID
        items_schema = schema.get("items")
        if not isinstance(items_schema, dict):
            return value
        out_arr: list[Any] | None = None
        for idx, item in enumerate(value):
            nxt = _validate_schema_value(item, items_schema, component, f"{path}/{idx}", ctx)
            if nxt is not item and out_arr is None:
                out_arr = list(value[:idx])
            if out_arr is not None and nxt is not _INVALID:
                out_arr.append(nxt)
        return out_arr if out_arr is not None else value

    # Scalar / enum leaf
    if isinstance(schema.get("enum"), list):
        if ctx.partial:
            return value
        if _js_type(value) not in ("string", "number", "boolean"):
            return value
        if value in schema["enum"]:
            return value
        expected = f"one of [{', '.join(json.dumps(v) for v in schema['enum'])}]"
        ctx.push_error(
            code="type-mismatch",
            component=component,
            path=path,
            message=f'field "{path}" expects {expected} but got {json.dumps(value)}',
        )
        return _INVALID

    if "const" in schema:
        if ctx.partial:
            return value
        if value != schema["const"]:
            ctx.push_error(
                code="type-mismatch",
                component=component,
                path=path,
                message=f'field "{path}" expects {json.dumps(schema["const"])} but got {json.dumps(value)}',
            )
            return _INVALID
        return value

    expected_type: str | None = None
    if tp == "string":
        expected_type = "string"
    elif tp in ("number", "integer"):
        expected_type = "number"
    elif tp == "boolean":
        expected_type = "boolean"

    if expected_type is not None:
        actual = _js_type(value)
        if actual != expected_type:
            ctx.push_error(
                code="type-mismatch",
                component=component,
                path=path,
                message=f'field "{path}" expects {expected_type} but got {actual}',
            )
            return _INVALID
    return value


def _is_runtime_call(name: str, ctx: _MatCtx) -> bool:
    return (
        name in BUILTIN_FUNCTIONS
        or name in BUILTIN_ACTIONS
        or name in ctx.func_defs
        or name in ctx.action_defs
        or name in RESERVED_CALLS
    )


def _resolve_ref(name: str, ctx: _MatCtx, mode: str) -> Any:
    if name in ctx.visited or name not in ctx.syms:
        ctx.unres.append(name)
        return UnresolvedRefNode(n=name) if mode == "expr" else None

    target = ctx.syms[name]
    ctx.unreached.discard(name)
    if isinstance(target, CompNode) and target.name in ("Query", "Mutation"):
        ref_type = "mutation" if target.name == "Mutation" else "query"
        return RuntimeRefNode(n=name, ref_type=ref_type)

    key = f"{mode}:{name}"
    if key in ctx.memo:
        return ctx.memo[key]

    ctx.visited.add(name)
    prev_id = ctx.current_stmt_id
    ctx.current_stmt_id = name
    try:
        unres_before = len(ctx.unres)
        val = _materialize_value(target, ctx) if mode == "value" else _materialize_expr(target, ctx)
        if mode == "value" and isinstance(val, ElementNode):
            if val.statement_id is None or val.statement_id == name:
                val.statement_id = name
            else:
                val = ElementNode(
                    type_name=val.type_name,
                    props=val.props,
                    statement_id=name,
                    partial=val.partial,
                )
        if len(ctx.unres) == unres_before:
            ctx.memo[key] = val
        return val
    finally:
        ctx.current_stmt_id = prev_id
        ctx.visited.discard(name)


def _map_call_args(
    name: str,
    args: list[ASTNode],
    params: list[_ParamDef],
    *,
    is_action: bool,
    ctx: _MatCtx,
) -> bool:
    if len(args) > len(params):
        ctx.push_error(
            code="excess-args",
            component=name,
            path="",
            message=f"{name} takes {len(params)} arg(s), got {len(args)} ({len(args) - len(params)} excess dropped)",
        )
    invalid = False
    errors_before = len(ctx.errors)
    for i, p in enumerate(params):
        arg = args[i] if i < len(args) else None
        if arg is None:
            ok, lit_v = True, None
        else:
            ok, lit_v = _literal_value(arg)
        if not ok:
            continue
        if lit_v is None:
            if not p.required or p.has_default:
                continue
            code = "null-required" if arg is not None else "missing-required"
            sig = _build_params_signature(name, params)
            msg = (
                f'required field "/{p.name}" cannot be null — signature: {sig}'
                if arg is not None
                else f'missing required field "/{p.name}" — signature: {sig}'
            )
            ctx.push_error(code=code, component=name, path=f"/{p.name}", message=msg, hint=f"Signature: {sig}")
            invalid = True
            continue
        if p.schema is not None:
            nxt = _validate_schema_value(lit_v, p.schema, name, f"/{p.name}", ctx)
            if nxt is _INVALID:
                nxt = _resolve_invalid(p.required, p.has_default, p.default_value)
                if nxt is _INVALID:
                    invalid = True
                elif nxt is _OMIT and i < len(args):
                    args[i] = NullNode()
                elif nxt is not _OMIT:
                    args[i] = _to_literal_ast(nxt)
            elif nxt is not lit_v:
                args[i] = _to_literal_ast(nxt)

    if is_action and len(ctx.errors) > errors_before:
        invalid = True
    return not invalid


def _materialize_call(node: CompNode, ctx: _MatCtx, rec_fn: Any) -> ASTNode:
    args = [rec_fn(a) for a in node.args]
    if node.name in BUILTIN_FUNCTIONS or node.name in BUILTIN_ACTIONS:
        return CompNode(name=node.name, args=args, is_builtin=node.is_builtin)
    if node.name in ctx.func_defs:
        ok = _map_call_args(node.name, args, ctx.func_defs[node.name], is_action=False, ctx=ctx)
        return CompNode(name=node.name, args=args, is_builtin=True) if ok else NullNode()
    if node.name in ctx.action_defs:
        ok = _map_call_args(node.name, args, ctx.action_defs[node.name], is_action=True, ctx=ctx)
        if ok:
            return CompNode(name=node.name, args=args, is_builtin=True)
        return CompNode(name="Action", args=[ArrNode(items=[])], is_builtin=True)
    return CompNode(name=node.name, args=args, is_builtin=node.is_builtin)


def _materialize_expr(node: ASTNode, ctx: _MatCtx, scoped: frozenset[str] = frozenset()) -> ASTNode:
    if isinstance(node, RefNode):
        return node if node.n in scoped else _resolve_ref(node.n, ctx, "expr")
    if isinstance(node, UnresolvedRefNode):
        return node
    if isinstance(node, CompNode):
        if node.is_builtin and not _is_runtime_call(node.name, ctx):
            ctx.push_error(
                code="unknown-function",
                component=node.name,
                path="",
                message=f'Unknown function "@{node.name}": not a built-in or action step. The call evaluates to null',
            )
            return NullNode()
        if node.name == "Each" and node.is_builtin and len(node.args) >= 3:
            var_arg = node.args[1]
            var_name = var_arg.n if isinstance(var_arg, RefNode) else (var_arg.v if isinstance(var_arg, StrNode) else None)
            if var_name:
                next_scoped = scoped | {var_name}
                new_args = [
                    a if i == 1 else _materialize_expr(a, ctx, next_scoped)
                    for i, a in enumerate(node.args)
                ]
                return CompNode(name="Each", args=new_args, is_builtin=True)
        if _is_runtime_call(node.name, ctx):
            return _materialize_call(node, ctx, lambda a: _materialize_expr(a, ctx, scoped))
        new_args = [_materialize_expr(a, ctx, scoped) for a in node.args]
        if node.name not in ctx.cat:
            ctx.push_error(
                code="unknown-component",
                component=node.name,
                path="",
                message=f'Unknown component "{node.name}"',
            )
        return CompNode(name=node.name, args=new_args, is_builtin=node.is_builtin)
    if isinstance(node, ArrNode):
        return ArrNode(items=[_materialize_expr(e, ctx, scoped) for e in node.items])
    if isinstance(node, ObjNode):
        return ObjNode(entries=[(k, _materialize_expr(v, ctx, scoped)) for k, v in node.entries])
    if isinstance(node, BinOpNode):
        return BinOpNode(
            op=node.op,
            left=_materialize_expr(node.left, ctx, scoped),
            right=_materialize_expr(node.right, ctx, scoped),
        )
    if isinstance(node, UnaryNode):
        return UnaryNode(op=node.op, operand=_materialize_expr(node.operand, ctx, scoped))
    if isinstance(node, TernaryNode):
        return TernaryNode(
            cond=_materialize_expr(node.cond, ctx, scoped),
            then_branch=_materialize_expr(node.then_branch, ctx, scoped),
            else_branch=_materialize_expr(node.else_branch, ctx, scoped),
        )
    if isinstance(node, MemberNode):
        return MemberNode(obj=_materialize_expr(node.obj, ctx, scoped), prop=node.prop)
    if isinstance(node, IndexNode):
        return IndexNode(obj=_materialize_expr(node.obj, ctx, scoped), idx=_materialize_expr(node.idx, ctx, scoped))
    if isinstance(node, AssignNode):
        return AssignNode(target=node.target, value=_materialize_expr(node.value, ctx, scoped))
    return node


def _materialize_value(node: ASTNode, ctx: _MatCtx) -> Any:
    if isinstance(node, RefNode):
        return _resolve_ref(node.n, ctx, "value")
    if isinstance(node, StrNode):
        return node.v
    if isinstance(node, NumNode):
        return node.v
    if isinstance(node, BoolNode):
        return node.v
    if isinstance(node, (NullNode, UnresolvedRefNode)):
        return None
    if isinstance(node, ArrNode):
        items: list[Any] = []
        for el in node.items:
            if isinstance(el, UnresolvedRefNode):
                continue
            val = _materialize_value(el, ctx)
            if val is None and isinstance(el, (CompNode, RefNode)):
                continue
            items.append(val)
        return items
    if isinstance(node, ObjNode):
        return {k: _materialize_value(v, ctx) for k, v in node.entries}
    if isinstance(node, CompNode):
        name = node.name
        args = node.args
        if node.is_builtin and not _is_runtime_call(name, ctx):
            ctx.push_error(
                code="unknown-function",
                component=name,
                path="",
                message=f'Unknown function "@{name}": not a built-in or action step. The call evaluates to null',
            )
            return None
        if name in ("Query", "Mutation"):
            ctx.push_error(
                code="inline-reserved",
                component=name,
                path="",
                message=f"{name}() must be declared as a top-level statement, not used inline as a value",
            )
            return None
        if _is_runtime_call(name, ctx):
            if name == "Each" and len(args) >= 3:
                var_arg = args[1]
                var_name = var_arg.n if isinstance(var_arg, RefNode) else (var_arg.v if isinstance(var_arg, StrNode) else None)
                if var_name:
                    next_scoped = frozenset({var_name})
                    new_args = [
                        a if i == 1 else _materialize_expr(a, ctx, next_scoped)
                        for i, a in enumerate(args)
                    ]
                    return CompNode(name="Each", args=new_args, is_builtin=True)
            return _materialize_call(node, ctx, lambda a: _materialize_expr(a, ctx))

        params = ctx.cat.get(name)
        if params is None:
            ctx.push_error(
                code="unknown-component",
                component=name,
                path="",
                message=f'Unknown component "{name}"',
            )
            return None

        props: dict[str, Any] = {}
        drop_comp = False
        for i in range(min(len(params), len(args))):
            p = params[i]
            val = _materialize_value(args[i], ctx)
            props[p.name] = val
            if p.schema is not None:
                nxt = _validate_schema_value(val, p.schema, name, f"/{p.name}", ctx)
                if nxt is _INVALID:
                    nxt = _resolve_invalid(p.required, p.has_default, p.default_value)
                    if nxt is _INVALID:
                        drop_comp = True
                    elif nxt is _OMIT:
                        props.pop(p.name, None)
                if nxt is not _INVALID and nxt is not _OMIT:
                    props[p.name] = nxt

        if len(args) > len(params):
            ctx.push_error(
                code="excess-args",
                component=name,
                path="",
                message=f"{name} takes {len(params)} arg(s), got {len(args)} ({len(args) - len(params)} excess dropped)",
            )

        sig = _build_params_signature(name, params)
        missing_req = [
            p for p in params if p.required and (p.name not in props or props[p.name] is None)
        ]
        still_invalid: list[_ParamDef] = []
        for p in missing_req:
            if p.has_default:
                props[p.name] = copy.deepcopy(p.default_value)
            else:
                still_invalid.append(p)
        if still_invalid:
            for p in still_invalid:
                code = "null-required" if p.name in props else "missing-required"
                msg = (
                    f'required field "/{p.name}" cannot be null — signature: {sig}'
                    if p.name in props
                    else f'missing required field "/{p.name}" — signature: {sig}'
                )
                ctx.push_error(code=code, component=name, path=f"/{p.name}", message=msg, hint=f"Signature: {sig}")
            return None

        if drop_comp:
            return None

        return ElementNode(type_name=name, props=props, partial=ctx.partial)

    if _is_runtime_expr(node):
        return _materialize_expr(node, ctx)
    return node


def _find_query_cycles(queries: list[QueryStatementInfo]) -> list[list[str]]:
    order = {q.statement_id: i for i, q in enumerate(queries)}
    reads = {q.statement_id: (q.wait_for or []) for q in queries}
    done: set[str] = set()
    path: list[str] = []
    cycles: list[list[str]] = []

    def visit(qid: str) -> None:
        path.append(qid)
        for dep in reads.get(qid, ()):
            if dep in path:
                at = path.index(dep)
                cycles.append(sorted(path[at:], key=lambda x: order[x]))
            elif dep in reads and dep not in done:
                visit(dep)
        path.pop()
        done.add(qid)

    for q in queries:
        if q.statement_id not in done:
            visit(q.statement_id)
    return cycles


class Parser:
    """Batch OpenUI Lang 1.1 parser."""

    def __init__(self, library: Library | dict[str, Any], root: str | None = None) -> None:
        if isinstance(library, Library):
            self.library = library
            schema = library.to_json_schema()
            self.root_component = root if root is not None else library.root
        else:
            schema = library
            self.library = None
            self.root_component = root

        defs = schema.get("$defs") or {}
        top_props = schema.get("properties") or {}
        self.cat: dict[str, list[_ParamDef]] = {
            name: _extract_params(defs.get(name))
            for name in top_props.keys()
        }
        self.func_defs: dict[str, list[_ParamDef]] = {
            name: _extract_params(fdef.get("params"))
            for name, fdef in (schema.get("functions") or {}).items()
        }
        self.action_defs: dict[str, list[_ParamDef]] = {
            name: _extract_params(adef.get("params"))
            for name, adef in (schema.get("actions") or {}).items()
        }

    def parse(self, raw_text: str) -> ParseResult:
        prepared = prepare_source(raw_text)
        closed_text, was_inc = auto_close(prepared)
        return self._parse_prepared(closed_text, incomplete=was_inc, is_streaming=False)

    def _parse_prepared(
        self,
        prepared: str,
        *,
        incomplete: bool,
        is_streaming: bool,
        raw_stmts_override: list[RawStmt] | None = None,
    ) -> ParseResult:
        if raw_stmts_override is not None:
            raw_stmts = raw_stmts_override
        else:
            tokens = tokenize(prepared)
            raw_stmts = split_statements(tokens)

        if not raw_stmts:
            res = ParseResult(
                root=None,
                meta=ParseMeta(incomplete=incomplete, statement_count=0),
            )
            if prepared.strip() and not is_streaming:
                res.meta.errors.append(
                    OpenUIError(
                        source="parser",
                        code="parse-failed",
                        message="Response has text but yielded no statements",
                    )
                )
            return res

        # Classify statements; later duplicate names overwrite earlier ones (§2.4)
        syms: dict[str, ASTNode] = {}
        classified: dict[str, tuple[str, ASTNode]] = {}
        order: list[str] = []
        for rs in raw_stmts:
            expr = parse_expression(rs.tokens)
            if isinstance(expr, CompNode) and expr.name == "Query":
                kind = "query"
            elif isinstance(expr, CompNode) and expr.name == "Mutation":
                kind = "mutation"
            elif rs.id_token_type == T.StateVar:
                kind = "state"
            else:
                kind = "value"
            if rs.id not in classified:
                order.append(rs.id)
            else:
                order.remove(rs.id)
                order.append(rs.id)
            classified[rs.id] = (kind, expr)
            syms[rs.id] = expr

        value_ids = {sid for sid, (k, _) in classified.items() if k == "value"}
        ctx = _MatCtx(
            syms=syms,
            cat=self.cat,
            func_defs=self.func_defs,
            action_defs=self.action_defs,
            partial=is_streaming,
            unreached=set(value_ids),
        )

        # Extract state declarations, queries, mutations
        state_decls: dict[str, Any] = {}
        query_stmts: list[QueryStatementInfo] = []
        mutation_stmts: list[MutationStatementInfo] = []

        for sid in order:
            kind, expr = classified[sid]
            if kind == "state":
                ctx.current_stmt_id = sid
                mat = _materialize_value(expr, ctx)
                state_decls[sid] = _eval_state_default(mat, state_decls)
                ctx.current_stmt_id = None
            elif kind == "query":
                assert isinstance(expr, CompNode)
                ctx.current_stmt_id = sid
                qargs = [_materialize_expr(a, ctx) for a in expr.args]
                ctx.current_stmt_id = None
                deps = _collect_state_refs(qargs[1]) if len(qargs) > 1 else []
                wait_for = _collect_query_reads([qargs[0] if len(qargs) > 0 else None, qargs[1] if len(qargs) > 1 else None])
                query_stmts.append(
                    QueryStatementInfo(
                        statement_id=sid,
                        tool_ast=qargs[0] if len(qargs) > 0 else None,
                        args_ast=qargs[1] if len(qargs) > 1 else None,
                        defaults_ast=qargs[2] if len(qargs) > 2 else None,
                        refresh_ast=qargs[3] if len(qargs) > 3 else None,
                        deps=deps or None,
                        wait_for=wait_for or None,
                        complete=True,
                    )
                )
            elif kind == "mutation":
                assert isinstance(expr, CompNode)
                ctx.current_stmt_id = sid
                margs = [_materialize_expr(a, ctx) for a in expr.args]
                ctx.current_stmt_id = None
                mutation_stmts.append(
                    MutationStatementInfo(
                        statement_id=sid,
                        tool_ast=margs[0] if len(margs) > 0 else None,
                        args_ast=margs[1] if len(margs) > 1 else None,
                    )
                )

        for cycle in _find_query_cycles(query_stmts):
            ctx.current_stmt_id = cycle[0]
            ctx.push_error(
                code="query-cycle",
                component="Query",
                path="",
                message=f"Queries {', '.join(cycle)} read each other's results, so none of them can run first",
            )
            ctx.current_stmt_id = None

        # Auto-declare $vars referenced anywhere
        for sid in order:
            kind, expr = classified[sid]
            for dep in _collect_state_refs(expr):
                if dep not in state_decls:
                    state_decls[dep] = None

        # Entry resolution (§2.2)
        entry_id: str | None = None
        if "root" in syms:
            entry_id = "root"
        elif self.root_component:
            for sid in order:
                kind, expr = classified[sid]
                if kind == "value" and isinstance(expr, CompNode) and expr.name == self.root_component:
                    entry_id = sid
                    break
            if entry_id is not None and not is_streaming:
                ctx.current_stmt_id = entry_id
                ctx.push_error(
                    code="no-root",
                    component=self.root_component,
                    path="",
                    message=f"No root statement. Rendering the first statement that calls {self.root_component}",
                    severity="warning",
                )
                ctx.current_stmt_id = None

        root_val: Any = None
        if entry_id is not None:
            ctx.unreached.discard(entry_id)
            root_val = _resolve_ref(entry_id, ctx, "value")
            if not isinstance(root_val, ElementNode) and not _is_runtime_expr(root_val):
                # root evaluated to null or a non-component (e.g. string/number/unresolved)
                root_val = None
                if not is_streaming:
                    ctx.current_stmt_id = entry_id
                    ctx.push_error(
                        code="no-root",
                        component=self.root_component or "",
                        path="",
                        message="root does not evaluate to a component",
                    )
                    ctx.current_stmt_id = None
        else:
            if not is_streaming:
                ctx.push_error(
                    code="no-root",
                    component=self.root_component or "",
                    path="",
                    message=(
                        f"No root statement, and no statement calls {self.root_component}"
                        if self.root_component
                        else "No root statement"
                    ),
                )

        # Orphans: value statements not reached from entry (only when entry exists, §2.3)
        orphans = [sid for sid in order if sid in ctx.unreached] if entry_id is not None else []
        # Deduplicate unresolved preserving order
        seen_unres: set[str] = set()
        unresolved: list[str] = []
        for u in ctx.unres:
            if u not in seen_unres:
                seen_unres.add(u)
                unresolved.append(u)

        return ParseResult(
            root=root_val,
            meta=ParseMeta(
                incomplete=incomplete,
                unresolved=unresolved,
                orphaned=orphans,
                statement_count=len(raw_stmts),
                errors=ctx.errors,
            ),
            state_declarations=state_decls,
            query_statements=query_stmts,
            mutation_statements=mutation_stmts,
            statements=syms,
            statement_order=order,
        )


class StreamingParser:
    """Incremental chunk-by-chunk OpenUI Lang 1.1 parser (§4)."""

    def __init__(self, library: Library | dict[str, Any], root: str | None = None) -> None:
        self._parser = Parser(library, root=root)
        self._buffer = ""
        self._last_result: ParseResult = ParseResult(meta=ParseMeta(incomplete=True))

    def push(self, chunk: str, is_complete: bool = False) -> ParseResult:
        self._buffer += chunk
        return self.get_result(is_complete=is_complete)

    def set(self, text: str, is_complete: bool = False) -> ParseResult:
        self._buffer = text
        return self.get_result(is_complete=is_complete)

    def get_result(self, is_complete: bool = False) -> ParseResult:
        if is_complete:
            # At stream end, streaming MUST equal batch parse (§4)
            closed_text, was_inc = auto_close(prepare_source(self._buffer))
            res = self._parser._parse_prepared(closed_text, incomplete=was_inc, is_streaming=False)
            self._last_result = res
            return res

        parsed_msg = parse_message(self._buffer, streaming=True)
        extracted = extract_fences(parsed_msg.content)
        no_comments = strip_comments(extracted)

        # Split completed prefix vs pending tail at last newline (§4)
        if "\n" in no_comments:
            last_nl = no_comments.rfind("\n")
            head = no_comments[:last_nl]
            tail = no_comments[last_nl + 1 :]
        else:
            head = ""
            tail = no_comments

        # Check if head itself has unclosed brackets or open ternary -> treat whole thing with auto_close
        _, head_incomplete = auto_close(head)
        if head_incomplete or not head.strip():
            closed, was_inc = auto_close(no_comments.strip())
            res = self._parser._parse_prepared(closed, incomplete=was_inc, is_streaming=True)
            self._last_result = res
            return res

        # Parse completed statements from head
        head_stmts = split_statements(tokenize(head.strip()))
        completed_ids = {s.id for s in head_stmts}

        # Auto-close pending tail
        closed_tail, tail_inc = auto_close(tail.strip())
        tail_stmts = split_statements(tokenize(closed_tail)) if closed_tail else []

        # Rule 3 (§4): pending statement that needed implicit closing never overwrites completed one
        filtered_tail = [
            s for s in tail_stmts if not (tail_inc and s.id in completed_ids)
        ]
        combined = head_stmts + filtered_tail
        res = self._parser._parse_prepared(
            no_comments.strip(),
            incomplete=tail_inc,
            is_streaming=True,
            raw_stmts_override=combined,
        )
        self._last_result = res
        return res


def create_parser(library: Library | dict[str, Any], root: str | None = None) -> Parser:
    return Parser(library, root=root)


def create_streaming_parser(library: Library | dict[str, Any], root: str | None = None) -> StreamingParser:
    return StreamingParser(library, root=root)
