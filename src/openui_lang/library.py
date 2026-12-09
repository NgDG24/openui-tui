"""Library, ComponentDef, FunctionDef, ActionDef, and extend() for OpenUI Lang 1.1."""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field
from typing import Any, Callable

from .builtins import BUILTIN_ACTIONS, BUILTIN_FUNCTIONS

_IDENT_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")
_RESERVED_COMP_NAMES = frozenset({"Query", "Mutation", "Action"}) | BUILTIN_FUNCTIONS | BUILTIN_ACTIONS


@dataclass
class ComponentDef:
    name: str
    description: str
    props_schema: dict[str, Any]
    bindable_props: set[str] = field(default_factory=set)
    signature: str | None = None


@dataclass
class FunctionDef:
    name: str
    description: str
    params_schema: dict[str, Any]
    returns_schema: dict[str, Any] | None = None
    fn: Callable[[dict[str, Any]], Any] | None = None
    signature: str | None = None


@dataclass
class ActionDef:
    name: str
    description: str
    params_schema: dict[str, Any]
    signature: str | None = None


@dataclass
class ComponentGroup:
    name: str
    components: list[str]
    notes: list[str] = field(default_factory=list)


def mark_reactive(schema: dict[str, Any]) -> dict[str, Any]:
    """Mark a prop JSON Schema as reactive ($binding<type>)."""
    out = dict(schema)
    out["__reactive"] = True
    return out


def define_component(
    *,
    name: str,
    description: str = "",
    props: dict[str, Any] | None = None,
    bindable_props: set[str] | list[str] | None = None,
    signature: str | None = None,
) -> ComponentDef:
    if not name or not _IDENT_RE.match(name) or not ("A" <= name[0] <= "Z"):
        raise ValueError(f"Component name {name!r} must start with an uppercase letter and match identifier rules")
    if name in _RESERVED_COMP_NAMES:
        raise ValueError(f"Component name {name!r} is reserved")
    raw_props = copy.deepcopy(props) if props else {"type": "object", "properties": {}}
    if "type" not in raw_props:
        raw_props = {"type": "object", "properties": raw_props}
    bind_set = set(bindable_props or ())
    for k, v in (raw_props.get("properties") or {}).items():
        if isinstance(v, dict) and v.pop("__reactive", False):
            bind_set.add(k)
    return ComponentDef(
        name=name,
        description=description,
        props_schema=raw_props,
        bindable_props=bind_set,
        signature=signature,
    )


def define_function(
    *,
    name: str,
    description: str = "",
    params: dict[str, Any] | None = None,
    returns: dict[str, Any] | None = None,
    fn: Callable[[dict[str, Any]], Any] | None = None,
    signature: str | None = None,
) -> FunctionDef:
    if not name or not _IDENT_RE.match(name) or not ("A" <= name[0] <= "Z"):
        raise ValueError(f"Function name {name!r} must start with an uppercase letter")
    if name in _RESERVED_COMP_NAMES:
        raise ValueError(f"Function name {name!r} is reserved")
    raw_params = copy.deepcopy(params) if params else {"type": "object", "properties": {}}
    return FunctionDef(
        name=name,
        description=description,
        params_schema=raw_params,
        returns_schema=copy.deepcopy(returns) if returns else None,
        fn=fn,
        signature=signature,
    )


def define_action(
    *,
    name: str,
    description: str = "",
    params: dict[str, Any] | None = None,
    signature: str | None = None,
) -> ActionDef:
    if not name or not _IDENT_RE.match(name) or not ("A" <= name[0] <= "Z"):
        raise ValueError(f"Action name {name!r} must start with an uppercase letter")
    if name in _RESERVED_COMP_NAMES:
        raise ValueError(f"Action name {name!r} is reserved")
    raw_params = copy.deepcopy(params) if params else {"type": "object", "properties": {}}
    return ActionDef(
        name=name,
        description=description,
        params_schema=raw_params,
        signature=signature,
    )


def _format_type(prop_schema: Any, *, bindable: bool = False) -> str:
    if not isinstance(prop_schema, dict):
        t = "any"
    elif "$ref" in prop_schema:
        t = prop_schema["$ref"].split("/")[-1]
    elif "anyOf" in prop_schema or "oneOf" in prop_schema:
        opts = prop_schema.get("anyOf") or prop_schema.get("oneOf") or []
        parts = [_format_type(o) for o in opts]
        t = " | ".join(parts) if parts else "any"
    elif "enum" in prop_schema:
        import json
        t = " | ".join(json.dumps(v) for v in prop_schema["enum"])
    elif prop_schema.get("type") == "array":
        item_t = _format_type(prop_schema.get("items"))
        t = f"({item_t})[]" if " | " in item_t else f"{item_t}[]"
    elif prop_schema.get("type") == "object":
        props = prop_schema.get("properties")
        if isinstance(props, dict) and props:
            req = set(prop_schema.get("required") or [])
            fields = [
                f"{k}{'' if k in req else '?'}: {_format_type(v)}"
                for k, v in props.items()
            ]
            t = "{" + ", ".join(fields) + "}"
        else:
            t = "object"
    elif "type" in prop_schema:
        tp = prop_schema["type"]
        t = "number" if tp == "integer" else str(tp)
    else:
        t = "any"

    if bindable:
        return f"$binding<{t}>"
    return t


def _build_component_signature(comp: ComponentDef) -> str:
    if comp.signature:
        return comp.signature
    props = comp.props_schema.get("properties") or {}
    req = set(comp.props_schema.get("required") or [])
    parts: list[str] = []
    for k, v in props.items():
        is_req = k in req and not (isinstance(v, dict) and "default" in v)
        q = "" if is_req else "?"
        t = _format_type(v, bindable=(k in comp.bindable_props))
        parts.append(f"{k}{q}: {t}")
    return f"{comp.name}({', '.join(parts)})"


class Library:
    """OpenUI component, function, and action registry."""

    def __init__(
        self,
        *,
        components: list[ComponentDef] | dict[str, ComponentDef],
        root: str | None = None,
        id: str | None = None,
        version: str | None = None,
        component_groups: list[ComponentGroup | dict[str, Any]] | None = None,
        functions: list[FunctionDef] | dict[str, FunctionDef] | None = None,
        actions: list[ActionDef] | dict[str, ActionDef] | None = None,
        raw_schema: dict[str, Any] | None = None,
    ) -> None:
        self.id = id
        self.version = version
        self.root = root
        self.components: dict[str, ComponentDef] = (
            {c.name: c for c in components}
            if isinstance(components, list)
            else dict(components)
        )
        self.functions: dict[str, FunctionDef] = (
            {f.name: f for f in functions}
            if isinstance(functions, list)
            else dict(functions or {})
        )
        self.actions: dict[str, ActionDef] = (
            {a.name: a for a in actions}
            if isinstance(actions, list)
            else dict(actions or {})
        )
        self.component_groups: list[ComponentGroup] = []
        for g in component_groups or []:
            if isinstance(g, ComponentGroup):
                self.component_groups.append(g)
            else:
                self.component_groups.append(
                    ComponentGroup(
                        name=g["name"],
                        components=list(g.get("components") or []),
                        notes=list(g.get("notes") or []),
                    )
                )
        self._raw_schema = copy.deepcopy(raw_schema) if raw_schema else None

        if self.root and self.root not in self.components:
            raise ValueError(f"Root component {self.root!r} does not exist in components")

        for fname in self.functions:
            if fname in self.components:
                raise ValueError(f"Function {fname!r} collides with a component name")
        for aname in self.actions:
            if aname in self.components:
                raise ValueError(f"Action {aname!r} collides with a component name")

    def to_json_schema(self) -> dict[str, Any]:
        if self._raw_schema is not None:
            schema = copy.deepcopy(self._raw_schema)
        else:
            defs: dict[str, Any] = {}
            props: dict[str, Any] = {}
            for name, comp in self.components.items():
                props[name] = {"$ref": f"#/$defs/{name}"}
                cdef = copy.deepcopy(comp.props_schema)
                if comp.description and "description" not in cdef:
                    cdef["description"] = comp.description
                defs[name] = cdef
            schema = {"properties": props, "$defs": defs}

        if self.functions:
            schema["functions"] = {
                name: {
                    "description": f.description,
                    "params": copy.deepcopy(f.params_schema),
                    **({"returns": copy.deepcopy(f.returns_schema)} if f.returns_schema else {}),
                }
                for name, f in self.functions.items()
            }
        if self.actions:
            schema["actions"] = {
                name: {
                    "description": a.description,
                    "params": copy.deepcopy(a.params_schema),
                }
                for name, a in self.actions.items()
            }
        return schema

    def to_spec(self) -> dict[str, Any]:
        spec: dict[str, Any] = {}
        if self.id:
            spec["id"] = self.id
        if self.root:
            spec["root"] = self.root
        spec["schema"] = self.to_json_schema()
        spec["components"] = {
            name: {
                "signature": _build_component_signature(c),
                "description": c.description,
            }
            for name, c in self.components.items()
        }
        if self.component_groups:
            spec["componentGroups"] = [
                {
                    "name": g.name,
                    "components": list(g.components),
                    **({"notes": list(g.notes)} if g.notes else {}),
                }
                for g in self.component_groups
            ]
        if self.functions:
            spec["functions"] = {
                name: {
                    "signature": f.signature or f"{name}(...)",
                    "description": f.description,
                }
                for name, f in self.functions.items()
            }
        if self.actions:
            spec["actions"] = {
                name: {
                    "signature": a.signature or f"{name}(...)",
                    "description": a.description,
                }
                for name, a in self.actions.items()
            }
        return spec

    def extend(
        self,
        *,
        components: dict[str, Any] | None = None,
        functions: dict[str, Any] | None = None,
        actions: dict[str, Any] | None = None,
        root: str | None = None,
    ) -> Library:
        """Create a new Library by adding, overriding, or removing components/functions/actions (§2.8)."""
        new_comps = copy.deepcopy(self.components)
        new_funcs = copy.deepcopy(self.functions)
        new_actions = copy.deepcopy(self.actions)
        new_groups = copy.deepcopy(self.component_groups)
        new_root = root if root is not None else self.root

        if components:
            for item in components.get("add") or []:
                if isinstance(item, dict):
                    comp: ComponentDef = item["component"]
                    slots: list[str] = item.get("slots") or []
                else:
                    comp = item
                    slots = []
                if comp.name in new_comps:
                    raise ValueError(f"Component {comp.name!r} already exists")
                new_comps[comp.name] = comp
                for slot in slots:
                    parent_name, _, prop_name = slot.partition(".")
                    parent = new_comps.get(parent_name)
                    if parent:
                        pprops = parent.props_schema.get("properties") or {}
                        target_key = prop_name or next(iter(pprops), None)
                        if target_key and target_key in pprops:
                            ps = pprops[target_key]
                            ref_obj = {"$ref": f"#/$defs/{comp.name}"}
                            if ps.get("type") == "array" and isinstance(ps.get("items"), dict):
                                items = ps["items"]
                                if "anyOf" in items:
                                    items["anyOf"].append(ref_obj)
                            elif "anyOf" in ps:
                                ps["anyOf"].append(ref_obj)

            for comp in components.get("override") or []:
                if comp.name not in new_comps:
                    raise ValueError(f"Cannot override missing component {comp.name!r}")
                new_comps[comp.name] = comp

            for name in components.get("remove") or []:
                if name == new_root:
                    raise ValueError(f"Cannot remove root component {name!r}")
                new_comps.pop(name, None)
                for g in new_groups:
                    if name in g.components:
                        g.components.remove(name)

        if functions:
            for fn_def in functions.get("add") or []:
                if fn_def.name in new_funcs or fn_def.name in new_comps:
                    raise ValueError(f"Function {fn_def.name!r} already exists")
                new_funcs[fn_def.name] = fn_def

        if actions:
            for act_def in actions.get("add") or []:
                if act_def.name in new_actions or act_def.name in new_comps:
                    raise ValueError(f"Action {act_def.name!r} already exists")
                new_actions[act_def.name] = act_def

        return Library(
            components=new_comps,
            root=new_root,
            id=None,  # extend() does not inherit id per spec §2
            version=self.version,
            component_groups=new_groups,
            functions=new_funcs,
            actions=new_actions,
            raw_schema=None,
        )

    @classmethod
    def from_spec(
        cls,
        spec: dict[str, Any],
        *,
        functions_impl: dict[str, Callable[[dict[str, Any]], Any]] | None = None,
    ) -> Library:
        """Load a Library from an official LibrarySpec JSON document."""
        schema = spec.get("schema") or {}
        defs = schema.get("$defs") or {}
        comp_meta = spec.get("components") or {}

        comps: dict[str, ComponentDef] = {}
        for name, meta in comp_meta.items():
            sig = meta.get("signature") or ""
            desc = meta.get("description") or ""
            bindable = set(re.findall(r"(\w+)\??:\s*\$binding<", sig))
            props_schema = copy.deepcopy(defs.get(name) or {"type": "object", "properties": {}})
            comps[name] = ComponentDef(
                name=name,
                description=desc,
                props_schema=props_schema,
                bindable_props=bindable,
                signature=sig,
            )

        funcs: dict[str, FunctionDef] = {}
        for name, fdef in (schema.get("functions") or {}).items():
            fmeta = (spec.get("functions") or {}).get(name, {})
            funcs[name] = FunctionDef(
                name=name,
                description=fdef.get("description") or fmeta.get("description") or "",
                params_schema=copy.deepcopy(fdef.get("params") or {"type": "object", "properties": {}}),
                returns_schema=copy.deepcopy(fdef.get("returns")) if fdef.get("returns") else None,
                fn=(functions_impl or {}).get(name),
                signature=fmeta.get("signature"),
            )

        acts: dict[str, ActionDef] = {}
        for name, adef in (schema.get("actions") or {}).items():
            ameta = (spec.get("actions") or {}).get(name, {})
            acts[name] = ActionDef(
                name=name,
                description=adef.get("description") or ameta.get("description") or "",
                params_schema=copy.deepcopy(adef.get("params") or {"type": "object", "properties": {}}),
                signature=ameta.get("signature"),
            )

        return cls(
            components=comps,
            root=spec.get("root"),
            id=spec.get("id"),
            version=spec.get("version"),
            component_groups=spec.get("componentGroups"),
            functions=funcs,
            actions=acts,
            raw_schema=schema,
        )


def create_library(
    *,
    components: list[ComponentDef] | dict[str, ComponentDef],
    root: str | None = None,
    id: str | None = None,
    version: str | None = None,
    component_groups: list[ComponentGroup | dict[str, Any]] | None = None,
    functions: list[FunctionDef] | dict[str, FunctionDef] | None = None,
    actions: list[ActionDef] | dict[str, ActionDef] | None = None,
) -> Library:
    return Library(
        components=components,
        root=root,
        id=id,
        version=version,
        component_groups=component_groups,
        functions=functions,
        actions=actions,
    )
