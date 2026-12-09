"""Deterministic OpenUI Lang 1.1 system prompt generator (spec/prompt.md §4-5)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from .library import Library


@dataclass
class PromptOptions:
    tool_calls: bool | None = None
    bindings: bool | None = None
    builtin_functions: bool = False
    edit_mode: bool = False
    inline_mode: bool = False
    tools: list[str | dict[str, Any]] = field(default_factory=list)
    preamble: str | None = None
    examples: list[str] = field(default_factory=list)
    tool_examples: list[str] = field(default_factory=list)
    additional_rules: list[str] = field(default_factory=list)


def generate_system_prompt(
    library: Library | dict[str, Any],
    options: PromptOptions | dict[str, Any] | None = None,
) -> str:
    """Generate a deterministic OpenUI Lang system prompt from a Library or LibrarySpec."""
    spec = library.to_spec() if isinstance(library, Library) else library
    if options is None:
        opts = PromptOptions()
    elif isinstance(options, dict):
        opts = PromptOptions(
            tool_calls=options.get("toolCalls", options.get("tool_calls")),
            bindings=options.get("bindings"),
            builtin_functions=bool(options.get("builtinFunctions", options.get("builtin_functions", False))),
            edit_mode=bool(options.get("editMode", options.get("edit_mode", False))),
            inline_mode=bool(options.get("inlineMode", options.get("inline_mode", False))),
            tools=list(options.get("tools") or []),
            preamble=options.get("preamble"),
            examples=list(options.get("examples") or []),
            tool_examples=list(options.get("toolExamples", options.get("tool_examples")) or []),
            additional_rules=list(options.get("additionalRules", options.get("additional_rules")) or []),
        )
    else:
        opts = options

    tool_calls = opts.tool_calls if opts.tool_calls is not None else bool(opts.tools)
    bindings = opts.bindings if opts.bindings is not None else bool(tool_calls)

    sections: list[str] = []

    if opts.preamble:
        sections.append(opts.preamble.strip())

    # 1. Syntax rules
    root_name = spec.get("root") or "Stack"
    sections.append(
        "## OpenUI Lang Syntax Rules\n\n"
        "Respond with OpenUI Lang: one statement per line in the form `name = Expression`.\n"
        f"- Start with `root = {root_name}(...)` as the entry statement.\n"
        "- Arguments are positional in the exact parameter order shown below. Omit trailing optional arguments or pass `null` to skip an optional position.\n"
        "- Reference other statements by name anywhere in the program (hoisting is supported).\n"
        "- Pass a single action directly (`Button(\"Save\", @ToAssistant(\"Save\"))`), or wrap multiple actions in `Action([...])`."
    )

    # 2. Component list
    comps = spec.get("components") or {}
    groups = spec.get("componentGroups") or []
    grouped_names: set[str] = set()
    comp_lines: list[str] = ["## Components"]

    for grp in groups:
        gname = grp["name"]
        gcomps = [c for c in grp.get("components", []) if c in comps]
        if not gcomps:
            continue
        comp_lines.append(f"\n### {gname}")
        for note in grp.get("notes") or []:
            comp_lines.append(f"_{note}_")
        for cname in gcomps:
            grouped_names.add(cname)
            meta = comps[cname]
            comp_lines.append(f"- `{meta['signature']}` — {meta['description']}")

    ungrouped = [c for c in comps if c not in grouped_names]
    if ungrouped:
        if groups:
            comp_lines.append("\n### Other")
        for cname in ungrouped:
            meta = comps[cname]
            comp_lines.append(f"- `{meta['signature']}` — {meta['description']}")

    sections.append("\n".join(comp_lines))

    # 3. Built-in functions, custom functions, bindings, and tools
    custom_funcs = spec.get("functions") or {}
    custom_acts = spec.get("actions") or {}
    if tool_calls or bindings or opts.builtin_functions or custom_funcs:
        fn_lines = ["## Built-in Functions & Reactivity"]
        if tool_calls or bindings or opts.builtin_functions:
            fn_lines.append(
                "- Aggregation: `@Count(arr)`, `@First(arr)`, `@Last(arr)`, `@Sum(arr)`, `@Avg(arr)`, `@Min(arr)`, `@Max(arr)`\n"
                "- Transform: `@Filter(arr, field, op, value)`, `@Sort(arr, field, dir?)`, `@Each(arr, \"item\", template)`\n"
                "- Math: `@Round(num, decimals?)`, `@Abs(num)`, `@Floor(num)`, `@Ceil(num)`"
            )
        if custom_funcs:
            fn_lines.append("\n### Custom Functions")
            for fname, fmeta in custom_funcs.items():
                fn_lines.append(f"- `@{fmeta['signature']}` — {fmeta['description']}")
        if bindings:
            fn_lines.append(
                "\n### State & Actions\n"
                "- Declare reactive state with `$name = defaultValue`. Pass `$name` to `$binding<T>` props for two-way binding.\n"
                "- Built-in actions: `@Set($var, value)`, `@Reset($a, ...)`, `@Run(queryOrMutation)`, `@ToAssistant(message, context?)`, `@OpenUrl(url)`."
            )
        if custom_acts:
            fn_lines.append("\n### Custom Actions")
            for aname, ameta in custom_acts.items():
                fn_lines.append(f"- `@{ameta['signature']}` — {ameta['description']}")
        if tool_calls:
            fn_lines.append(
                "\n### Data Queries & Mutations\n"
                "- `data = Query(\"toolName\", {arg: val}, defaultValue, refreshSeconds?)` fetches on load and refetches when `$var` deps change.\n"
                "- `save = Mutation(\"toolName\", {arg: val})` runs only when triggered via `@Run(save)`."
            )
            if opts.tools:
                fn_lines.append("\nAvailable tools:")
                for t in opts.tools:
                    if isinstance(t, str):
                        fn_lines.append(f"- `{t}`")
                    else:
                        desc = t.get("description") or ""
                        inp = json.dumps(t.get("inputSchema")) if t.get("inputSchema") else "{}"
                        fn_lines.append(f"- `{t['name']}` ({inp}) — {desc}")
        sections.append("\n".join(fn_lines))

    # 4. Hoisting & streaming guidance
    sections.append(
        "## Streaming & Structure\n"
        "- Emit `root = ...` first, then define referenced child statements below it so the UI streams progressively top-down."
    )

    # 5. Edit mode / inline mode / examples / extra rules
    if opts.edit_mode:
        sections.append(
            "## Edit Mode\n"
            "Output only the changed or new `name = ...` statements to patch the existing UI. "
            "Use `name = null` at top level to delete a statement."
        )
    if opts.inline_mode:
        sections.append(
            "## Inline Mode\n"
            "Wrap OpenUI Lang programs inside ```openui-lang code fences with brief prose outside. "
            "If the user only asks a plain question, answer in text without a fence."
        )
    if opts.examples:
        sections.append("## Examples\n" + "\n\n".join(opts.examples))
    if opts.tool_examples:
        sections.append("## Tool Examples\n" + "\n\n".join(opts.tool_examples))
    if opts.additional_rules:
        sections.append("## Additional Rules\n" + "\n".join(f"- {r}" for r in opts.additional_rules))

    return "\n\n".join(sections)
