"""AST and ElementTree evaluator for OpenUI Lang 1.1 (§3, §5.2, §6.3)."""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any, Callable

from .builtins import BUILTIN_ACTIONS, BUILTIN_FUNCTIONS, eval_builtin
from .coercion import (
    is_element_node,
    is_loosely_equal,
    normalize_num,
    to_boolean,
    to_js_string,
    to_number,
)
from .library import Library
from .parser import _extract_params, _is_only_component_slot, _validate_schema_value, _MatCtx
from .types import (
    ActionPlan,
    ActionStep,
    ArrNode,
    AssignNode,
    ASTNode,
    BinOpNode,
    BoolNode,
    CompNode,
    ElementNode,
    IndexNode,
    MemberNode,
    NullNode,
    NumNode,
    ObjNode,
    OpenUIError,
    ReactiveBinding,
    RefNode,
    RuntimeRefNode,
    StateRefNode,
    StrNode,
    TernaryNode,
    UnaryNode,
    UnresolvedRefNode,
)


@dataclass
class EvaluationContext:
    get_state: Callable[[str], Any]
    resolve_ref: Callable[[str], Any] | None = None
    functions: dict[str, Any] = field(default_factory=dict)
    actions: dict[str, Any] = field(default_factory=dict)
    library: Library | None = None
    on_error: Callable[[OpenUIError], None] | None = None
    locals: dict[str, Any] = field(default_factory=dict)
    current_stmt_id: str | None = None


def _substitute_locals(node: Any, locals_map: dict[str, Any]) -> Any:
    """Eagerly substitute loop variables from `@Each` into deferred ASTs (§3.5)."""
    if not locals_map:
        return node
    if isinstance(node, RefNode):
        if node.n in locals_map:
            return locals_map[node.n]
        return node
    if isinstance(node, ArrNode):
        return ArrNode(items=[_substitute_locals(x, locals_map) for x in node.items])
    if isinstance(node, ObjNode):
        return ObjNode(entries=[(k, _substitute_locals(v, locals_map)) for k, v in node.entries])
    if isinstance(node, CompNode):
        if node.name == "Each" and len(node.args) >= 3:
            var_arg = node.args[1]
            inner_var = var_arg.n if isinstance(var_arg, RefNode) else (var_arg.v if isinstance(var_arg, StrNode) else None)
            inner_locals = {k: v for k, v in locals_map.items() if k != inner_var}
            return CompNode(
                name=node.name,
                args=[
                    _substitute_locals(node.args[0], locals_map),
                    node.args[1],
                    _substitute_locals(node.args[2], inner_locals),
                ],
                is_builtin=node.is_builtin,
            )
        return CompNode(
            name=node.name,
            args=[_substitute_locals(a, locals_map) for a in node.args],
            is_builtin=node.is_builtin,
        )
    if isinstance(node, MemberNode):
        return MemberNode(obj=_substitute_locals(node.obj, locals_map), prop=node.prop)
    if isinstance(node, IndexNode):
        return IndexNode(obj=_substitute_locals(node.obj, locals_map), idx=_substitute_locals(node.idx, locals_map))
    if isinstance(node, UnaryNode):
        return UnaryNode(op=node.op, operand=_substitute_locals(node.operand, locals_map))
    if isinstance(node, BinOpNode):
        return BinOpNode(
            op=node.op,
            left=_substitute_locals(node.left, locals_map),
            right=_substitute_locals(node.right, locals_map),
        )
    if isinstance(node, TernaryNode):
        return TernaryNode(
            cond=_substitute_locals(node.cond, locals_map),
            then_branch=_substitute_locals(node.then_branch, locals_map),
            else_branch=_substitute_locals(node.else_branch, locals_map),
        )
    if isinstance(node, AssignNode):
        return AssignNode(target=node.target, value=_substitute_locals(node.value, locals_map))
    return node


def _build_action_step(node: CompNode, ctx: EvaluationContext) -> ActionStep | None:
    name = node.name
    args = node.args

    if name == "Set":
        if len(args) < 2 or not isinstance(args[0], StateRefNode):
            return None
        val_ast = _substitute_locals(args[1], ctx.locals)
        return ActionStep(type="set", target=args[0].n, value_ast=val_ast)

    if name == "Reset":
        targets = [a.n for a in args if isinstance(a, StateRefNode)]
        return ActionStep(type="reset", targets=targets)

    if name == "Run":
        if not args:
            return None
        a0 = args[0]
        if isinstance(a0, (RuntimeRefNode, RefNode)):
            return ActionStep(type="run", statement_id=a0.n)
        return None

    if name == "ToAssistant":
        msg = to_js_string(evaluate(args[0], ctx)) if len(args) > 0 else ""
        context_val = evaluate(args[1], ctx) if len(args) > 1 else None
        return ActionStep(type="continue_conversation", message=msg, context=context_val)

    if name == "OpenUrl":
        url = to_js_string(evaluate(args[0], ctx)) if len(args) > 0 else ""
        return ActionStep(type="open_url", url=url)

    # Custom action from library
    act_def = ctx.actions.get(name) or (ctx.library.actions.get(name) if ctx.library else None)
    if act_def is not None:
        params = _extract_params(act_def.params_schema if hasattr(act_def, "params_schema") else act_def.get("params"))
        params_dict: dict[str, Any] = {}
        valid = True
        for i, p in enumerate(params):
            if i < len(args):
                val = evaluate(args[i], ctx)
            else:
                val = copy.deepcopy(p.default_value) if p.has_default else None
            if val is None:
                if p.required and not p.has_default:
                    valid = False
                    break
                continue
            if p.schema is not None:
                mctx = _MatCtx(syms={}, cat={}, func_defs={}, action_defs={}, partial=False, current_stmt_id=ctx.current_stmt_id)
                checked = _validate_schema_value(val, p.schema, name, f"/{p.name}", mctx)
                if mctx.errors:
                    if ctx.on_error:
                        for err in mctx.errors:
                            err.source = "runtime"
                            err.code = "runtime-error"
                            ctx.on_error(err)
                    valid = False
                    break
                val = checked
            params_dict[p.name] = val
        if not valid:
            return None
        return ActionStep(type="custom", name=name, params=params_dict)

    return None


def evaluate(node: Any, ctx: EvaluationContext) -> Any:
    """Evaluate an ASTNode or literal value in the given EvaluationContext."""
    if not isinstance(node, ASTNode):
        if isinstance(node, list):
            return [evaluate(x, ctx) for x in node]
        if isinstance(node, dict) and not is_element_node(node):
            return {k: evaluate(v, ctx) for k, v in node.items()}
        return node

    if isinstance(node, StrNode):
        return node.v
    if isinstance(node, NumNode):
        return node.v
    if isinstance(node, BoolNode):
        return node.v
    if isinstance(node, (NullNode, UnresolvedRefNode)):
        return None
    if isinstance(node, StateRefNode):
        return ctx.get_state(node.n)
    if isinstance(node, RefNode):
        if node.n in ctx.locals:
            return ctx.locals[node.n]
        return ctx.resolve_ref(node.n) if ctx.resolve_ref else None
    if isinstance(node, RuntimeRefNode):
        return ctx.resolve_ref(node.n) if ctx.resolve_ref else None
    if isinstance(node, AssignNode):
        return ReactiveBinding(target=node.target, value_ast=node.value)

    if isinstance(node, ArrNode):
        items: list[Any] = []
        for el in node.items:
            if isinstance(el, UnresolvedRefNode):
                continue
            items.append(evaluate(el, ctx))
        return items

    if isinstance(node, ObjNode):
        return {k: evaluate(v, ctx) for k, v in node.entries}

    if isinstance(node, UnaryNode):
        val = evaluate(node.operand, ctx)
        if node.op == "!":
            return not to_boolean(val)
        return normalize_num(-to_number(val))

    if isinstance(node, BinOpNode):
        op = node.op
        if op == "&&":
            lv = evaluate(node.left, ctx)
            return evaluate(node.right, ctx) if to_boolean(lv) else lv
        if op == "||":
            lv = evaluate(node.left, ctx)
            return lv if to_boolean(lv) else evaluate(node.right, ctx)

        lv = evaluate(node.left, ctx)
        rv = evaluate(node.right, ctx)

        if op == "+":
            if isinstance(lv, str) or isinstance(rv, str):
                return to_js_string(lv) + to_js_string(rv)
            return normalize_num(to_number(lv) + to_number(rv))
        if op == "-":
            return normalize_num(to_number(lv) - to_number(rv))
        if op == "*":
            return normalize_num(to_number(lv) * to_number(rv))
        if op == "/":
            d = to_number(rv)
            return 0 if d == 0 else normalize_num(to_number(lv) / d)
        if op == "%":
            d = to_number(rv)
            return 0 if d == 0 else normalize_num(to_number(lv) % d)
        if op == "==":
            return is_loosely_equal(lv, rv)
        if op == "!=":
            return not is_loosely_equal(lv, rv)
        if op == ">":
            return to_number(lv) > to_number(rv)
        if op == "<":
            return to_number(lv) < to_number(rv)
        if op == ">=":
            return to_number(lv) >= to_number(rv)
        if op == "<=":
            return to_number(lv) <= to_number(rv)

    if isinstance(node, TernaryNode):
        cond = evaluate(node.cond, ctx)
        branch = node.then_branch if to_boolean(cond) else node.else_branch
        return evaluate(branch, ctx)

    if isinstance(node, MemberNode):
        obj = evaluate(node.obj, ctx)
        if obj is None:
            return None
        if isinstance(obj, list):
            if node.prop == "length":
                return len(obj)
            def _pluck(el: Any) -> Any:
                if isinstance(el, dict) and not is_element_node(el):
                    return el.get(node.prop)
                if isinstance(el, list):
                    if node.prop == "length":
                        return len(el)
                    try:
                        idx = int(node.prop)
                        return el[idx] if 0 <= idx < len(el) else None
                    except ValueError:
                        return None
                return None

            return [_pluck(el) for el in obj]
        if isinstance(obj, dict) and not is_element_node(obj):
            return obj.get(node.prop)
        return None

    if isinstance(node, IndexNode):
        obj = evaluate(node.obj, ctx)
        idx = evaluate(node.idx, ctx)
        if obj is None or idx is None:
            return None
        if isinstance(obj, list):
            i = int(to_number(idx))
            return obj[i] if 0 <= i < len(obj) else None
        if isinstance(obj, dict) and not is_element_node(obj):
            return obj.get(to_js_string(idx))
        return None

    if isinstance(node, CompNode):
        name = node.name
        # Actions
        if name == "Action":
            if not node.args or not isinstance(node.args[0], ArrNode):
                return ActionPlan(steps=[])
            steps: list[ActionStep] = []
            for item in node.args[0].items:
                if isinstance(item, CompNode):
                    step = _build_action_step(item, ctx)
                    if step is not None:
                        steps.append(step)
            return ActionPlan(steps=steps)

        if name in BUILTIN_ACTIONS or name in ctx.actions or (ctx.library and name in ctx.library.actions):
            step = _build_action_step(node, ctx)
            return ActionPlan(steps=[step] if step is not None else [])

        # @Each
        if name == "Each":
            if len(node.args) < 3:
                return []
            arr = evaluate(node.args[0], ctx)
            if not isinstance(arr, list):
                return []
            var_arg = node.args[1]
            var_name = var_arg.n if isinstance(var_arg, RefNode) else (var_arg.v if isinstance(var_arg, StrNode) else None)
            if not var_name:
                return []
            template = node.args[2]
            out: list[Any] = []
            for item in arr:
                sub_locals = {**ctx.locals, var_name: item}
                sub_ctx = EvaluationContext(
                    get_state=ctx.get_state,
                    resolve_ref=ctx.resolve_ref,
                    functions=ctx.functions,
                    actions=ctx.actions,
                    library=ctx.library,
                    on_error=ctx.on_error,
                    locals=sub_locals,
                    current_stmt_id=ctx.current_stmt_id,
                )
                evaluated = evaluate(template, sub_ctx)
                if isinstance(evaluated, ElementNode):
                    evaluated = _evaluate_element(evaluated, sub_ctx)
                out.append(evaluated)
            return out

        # Built-in functions
        if name in BUILTIN_FUNCTIONS:
            eval_args = [evaluate(a, ctx) for a in node.args]
            return eval_builtin(name, eval_args)

        # Custom library functions (§3.6)
        fn_def = ctx.functions.get(name) or (ctx.library.functions.get(name) if ctx.library else None)
        if fn_def is not None:
            fn_callable = fn_def.fn if hasattr(fn_def, "fn") else fn_def.get("fn")
            params_schema = fn_def.params_schema if hasattr(fn_def, "params_schema") else fn_def.get("params")
            params = _extract_params(params_schema)
            kwargs: dict[str, Any] = {}
            for i, p in enumerate(params):
                if i < len(node.args):
                    val = evaluate(node.args[i], ctx)
                else:
                    val = copy.deepcopy(p.default_value) if p.has_default else None
                if val is None:
                    if p.required and not p.has_default:
                        return None
                    if p.has_default:
                        val = copy.deepcopy(p.default_value)
                    else:
                        continue
                kwargs[p.name] = val
            if fn_callable is None:
                return None
            try:
                return fn_callable(kwargs)
            except Exception as exc:
                if ctx.on_error:
                    ctx.on_error(
                        OpenUIError(
                            source="runtime",
                            code="runtime-error",
                            message=f"Function @{name} threw: {exc}",
                            statement_id=ctx.current_stmt_id,
                            component=name,
                        )
                    )
                return None

        # Catalog component inside expression (e.g. ternary or @Each template)
        comp_def = ctx.library.components.get(name) if ctx.library else None
        if comp_def is not None:
            params = _extract_params(comp_def.props_schema)
            props: dict[str, Any] = {}
            for i, p in enumerate(params):
                if i >= len(node.args):
                    break
                is_bind = p.name in comp_def.bindable_props
                props[p.name] = _evaluate_prop(node.args[i], ctx, bindable=is_bind)
            for p in params:
                if p.required and (p.name not in props or props[p.name] is None):
                    if p.has_default:
                        props[p.name] = copy.deepcopy(p.default_value)
                    else:
                        return None
            return ElementNode(type_name=name, props=props, statement_id=ctx.current_stmt_id)

    return None


def _evaluate_prop(val: Any, ctx: EvaluationContext, *, bindable: bool = False) -> Any:
    if val is None:
        return None
    if isinstance(val, ReactiveBinding):
        return val if bindable else ctx.get_state(val.target)
    if isinstance(val, ASTNode):
        if isinstance(val, StateRefNode) and bindable:
            return ReactiveBinding(target=val.n)
        res = evaluate(val, ctx)
        if isinstance(res, ElementNode):
            return _evaluate_element(res, ctx)
        if isinstance(res, list):
            return [_evaluate_element(x, ctx) if isinstance(x, ElementNode) else x for x in res]
        if isinstance(res, ReactiveBinding) and not bindable:
            return ctx.get_state(res.target)
        return res
    if isinstance(val, list):
        return [_evaluate_prop(x, ctx, bindable=bindable) for x in val]
    if isinstance(val, ElementNode):
        return _evaluate_element(val, ctx)
    if isinstance(val, ActionPlan):
        return val
    if isinstance(val, dict):
        return {k: _evaluate_prop(v, ctx, bindable=bindable) for k, v in val.items()}
    return val


def _evaluate_element(el: ElementNode, ctx: EvaluationContext) -> ElementNode:
    comp_def = ctx.library.components.get(el.type_name) if ctx.library else None
    bindable_set = comp_def.bindable_props if comp_def else set()
    prev_id = ctx.current_stmt_id
    if el.statement_id is not None:
        ctx.current_stmt_id = el.statement_id
    try:
        new_props: dict[str, Any] = {}
        for k, v in el.props.items():
            new_props[k] = _evaluate_prop(v, ctx, bindable=(k in bindable_set))
        return ElementNode(
            type_name=el.type_name,
            props=new_props,
            statement_id=el.statement_id,
            partial=el.partial,
        )
    finally:
        ctx.current_stmt_id = prev_id


def evaluate_root(root: ElementNode | None, ctx: EvaluationContext) -> ElementNode | None:
    """Evaluate a materialized ElementNode tree into render-ready props."""
    if root is None:
        return None
    if isinstance(root, ElementNode):
        return _evaluate_element(root, ctx)
    if isinstance(root, ASTNode):
        res = evaluate(root, ctx)
        if isinstance(res, ElementNode):
            return _evaluate_element(res, ctx)
    return None
