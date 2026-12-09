"""Tree serializer (`json_to_openui` / `serialize_to_openui`) (§9.2)."""

from __future__ import annotations

import json
import re
from typing import Any

from .library import Library
from .parser import _extract_params
from .types import ActionPlan, ActionStep, ElementNode, ReactiveBinding

_VALID_KEY_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")


def _to_var_name(type_name: str, used: set[str]) -> str:
    base = type_name[0].lower() + type_name[1:]
    if base not in used and base != "root":
        used.add(base)
        return base
    i = 2
    while f"{base}{i}" in used:
        i += 1
    name = f"{base}{i}"
    used.add(name)
    return name


def _serialize_action_step(step: ActionStep) -> str:
    if step.type == "continue_conversation":
        if step.context is not None:
            return f"@ToAssistant({json.dumps(step.message)}, {json.dumps(step.context)})"
        return f"@ToAssistant({json.dumps(step.message)})"
    if step.type == "open_url":
        return f"@OpenUrl({json.dumps(step.url)})"
    if step.type == "set":
        return f"@Set({step.target}, {json.dumps(step.value_ast) if not isinstance(step.value_ast, str) else json.dumps(step.value_ast)})"
    if step.type == "reset":
        return f"@Reset({', '.join(step.targets)})"
    if step.type == "run":
        return f"@Run({step.statement_id})"
    args = ", ".join(json.dumps(v) for v in step.params.values())
    return f"@{step.name}({args})"


def json_to_openui(
    root: ElementNode | dict[str, Any],
    library: Library | None = None,
    state_declarations: dict[str, Any] | None = None,
) -> str:
    """Serialize an evaluated ElementNode tree back into OpenUI Lang source text (§9.2)."""
    lines: list[str] = []
    used: set[str] = {"root"}

    def ser_val(v: Any, *, hoist_children: bool = True) -> str:
        if v is None:
            return "null"
        if isinstance(v, bool):
            return "true" if v else "false"
        if isinstance(v, (int, float)):
            return str(v)
        if isinstance(v, str):
            return json.dumps(v)
        if isinstance(v, ReactiveBinding):
            return v.target
        if isinstance(v, ActionPlan):
            if len(v.steps) == 1:
                return _serialize_action_step(v.steps[0])
            return f"Action([{', '.join(_serialize_action_step(s) for s in v.steps)}])"
        if isinstance(v, list):
            return f"[{', '.join(ser_val(x, hoist_children=hoist_children) for x in v)}]"
        if isinstance(v, ElementNode):
            if hoist_children:
                var_name = _to_var_name(v.type_name, used)
                call_str = ser_element_call(v)
                lines.append(f"{var_name} = {call_str}")
                return var_name
            return ser_element_call(v)
        if isinstance(v, dict):
            if v.get("type") == "element":
                el = ElementNode(type_name=v["typeName"], props=v.get("props") or {})
                return ser_val(el, hoist_children=hoist_children)
            entries: list[str] = []
            for k, val in v.items():
                key_str = k if _VALID_KEY_RE.match(k) else json.dumps(k)
                entries.append(f"{key_str}: {ser_val(val, hoist_children=hoist_children)}")
            return "{" + ", ".join(entries) + "}"
        return "null"

    def ser_element_call(el: ElementNode) -> str:
        comp_def = library.components.get(el.type_name) if library else None
        if comp_def:
            params = _extract_params(comp_def.props_schema)
            prop_order = [p.name for p in params]
        else:
            prop_order = list(el.props.keys())

        raw_args = [ser_val(el.props.get(p), hoist_children=True) for p in prop_order]
        # Trim trailing nulls (§9.2)
        while raw_args and raw_args[-1] == "null":
            raw_args.pop()
        return f"{el.type_name}({', '.join(raw_args)})"

    root_el = (
        root
        if isinstance(root, ElementNode)
        else ElementNode(type_name=root["typeName"], props=root.get("props") or {})
    )
    root_call = ser_element_call(root_el)
    out = [f"root = {root_call}"] + lines
    if state_declarations:
        for k, v in state_declarations.items():
            out.append(f"{k} = {json.dumps(v)}")
    return "\n".join(out)


serialize_to_openui = json_to_openui
