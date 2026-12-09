"""Official OpenUI 1.0 interaction conformance tests (headless RendererRuntime)."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from openui_lang import ElementNode, Library, ReactiveBinding, RendererRuntime

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures" / "openui-1.0"
SPEC = json.loads((FIXTURES_DIR / "library.json").read_text(encoding="utf-8"))
LIBRARY = Library.from_spec(SPEC)


def _handlers_of(runtime: RendererRuntime, root: ElementNode | None) -> tuple[dict[str, Any], dict[str, Any]]:
    clicks: dict[str, Any] = {}
    inputs: dict[str, Any] = {}

    def visit(val: Any, form_name: str | None) -> None:
        if isinstance(val, list):
            for item in val:
                visit(item, form_name)
            return
        if not isinstance(val, ElementNode):
            return
        p = val.props
        sid = val.statement_id or ""
        if val.type_name == "Form":
            visit(p.get("children"), p.get("name"))
            return
        if val.type_name == "Input":
            raw_val = p.get("value")
            if isinstance(raw_val, ReactiveBinding):
                inputs[sid] = lambda text, t=raw_val.target: runtime.store.set(t, text)
            else:
                fname = p.get("name")
                inputs[sid] = lambda text, fn=form_name, fld=fname: runtime.store.set_field(fn, "input", fld, text)
            return
        if val.type_name == "Button":
            clicks[sid] = lambda lbl=p.get("label", ""), fn=form_name, act=p.get("action"): runtime.trigger_action(lbl, fn, act)
            return
        for pv in p.values():
            visit(pv, form_name)

    visit(root, None)
    return clicks, inputs


def _discover_interaction_cases() -> list[tuple[str, Path]]:
    cases: list[tuple[str, Path]] = []
    for area_dir in sorted(FIXTURES_DIR.iterdir()):
        if not area_dir.is_dir():
            continue
        for case_dir in sorted(area_dir.iterdir()):
            if case_dir.is_dir() and (case_dir / "interactions.json").exists():
                cases.append((f"{area_dir.name}/{case_dir.name}#interactions", case_dir))
    return cases


INTERACTION_CASES = _discover_interaction_cases()


@pytest.mark.asyncio
@pytest.mark.parametrize("case_id,case_dir", INTERACTION_CASES, ids=[c[0] for c in INTERACTION_CASES])
async def test_conformance_interactions(case_id: str, case_dir: Path) -> None:
    program = (case_dir / "input.oui").read_text(encoding="utf-8")
    spec_data = json.loads((case_dir / "interactions.json").read_text(encoding="utf-8"))
    steps: list[dict[str, Any]] = spec_data["interactions"]
    expected: dict[str, Any] = spec_data["expected"]

    events: list[dict[str, Any]] = []
    tool_calls: list[dict[str, Any]] = []
    tools: dict[str, Any] = {}

    def set_tool(name: str, result: Any) -> None:
        async def _fn(args: dict[str, Any]) -> Any:
            tool_calls.append({"tool": name, "args": args})
            return result

        tools[name] = _fn

    idx = 0
    while idx < len(steps) and "tool" in steps[idx]:
        set_tool(steps[idx]["tool"], steps[idx]["result"])
        idx += 1

    runtime = RendererRuntime(library=LIBRARY, tool_provider=tools, on_action=events.append)

    async def settle() -> None:
        for _ in range(3):
            await asyncio.sleep(0)
            await runtime.settled()

    try:
        runtime.update(response=program, is_streaming=False, tool_provider=tools)
        await settle()

        while idx < len(steps):
            step = steps[idx]
            idx += 1
            if "tool" in step:
                set_tool(step["tool"], step["result"])
                continue
            clicks, inputs = _handlers_of(runtime, runtime.evaluated_root)
            if "type" in step:
                sid, txt = step["type"]
                handler = inputs.get(sid)
                assert handler is not None, f"step {idx}: no Input rendered for {sid}"
                handler(txt)
            else:
                sid = step["click"]
                handler = clicks.get(sid)
                assert handler is not None, f"step {idx}: no Button rendered for {sid}"
                await handler()
            await settle()

        want_events = expected.get("events") or []
        assert len(events) == len(want_events), f"events len mismatch: expected {want_events}, got {events}"
        for w, g in zip(want_events, events):
            for k, v in w.items():
                assert g.get(k) == v, f"event.{k} expected {v!r}, got {g.get(k)!r} in {g}"

        for k, v in (expected.get("state") or {}).items():
            assert runtime.store.get(k) == v, f"state {k}: expected {v!r}, got {runtime.store.get(k)!r}"

        dedup_calls = [c for i, c in enumerate(tool_calls) if i == 0 or c != tool_calls[i - 1]]
        if "toolCalls" in expected:
            assert dedup_calls == expected["toolCalls"]
    finally:
        runtime.unmount()
