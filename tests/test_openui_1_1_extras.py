"""OpenUI Lang 1.1 feature tests: @Each, message markers, library.extend, prompt, query cycles, random chunking."""

from __future__ import annotations

import asyncio
import json
import random
from pathlib import Path

import pytest

from openui_lang import (
    EvaluationContext,
    Library,
    PromptOptions,
    RendererRuntime,
    create_library,
    create_parser,
    create_streaming_parser,
    define_action,
    define_component,
    define_function,
    evaluate_root,
    format_message,
    generate_system_prompt,
    parse_message,
    strip_markers,
)

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures" / "openui-1.0"
SPEC = json.loads((FIXTURES_DIR / "library.json").read_text(encoding="utf-8"))
BASE_LIB = Library.from_spec(SPEC)


def test_each_iteration_and_action_capture() -> None:
    prog = """
$selected = null
$items = [{id: "T-1", title: "Login 500"}, {id: "T-2", title: "Billing timeout"}]
root = Stack(rows)
rows = @Each($items, "t", Button(t.title, Action([@Set($selected, t.id), @ToAssistant("Pick", {id: t.id})])))
"""
    events = []
    rt = RendererRuntime(library=BASE_LIB, on_action=events.append)
    root = rt.update(response=prog, is_streaming=False)
    assert root is not None
    buttons = root.props["children"]
    assert len(buttons) == 2
    assert buttons[0].props["label"] == "Login 500"
    assert buttons[1].props["label"] == "Billing timeout"

    asyncio.run(rt.trigger_action("Billing timeout", None, buttons[1].props["action"]))
    assert rt.store.get("$selected") == "T-2"
    assert events[0]["params"]["context"] == {"id": "T-2"}
    rt.unmount()


def test_message_protocol_and_streaming_holdback() -> None:
    raw = format_message(
        'root = Stack([Text("Hi")])',
        context={"formState": {"q": "ok"}},
        attributes={"library": "support@1.2.0"},
        end=True,
    )
    parsed = parse_message(raw)
    assert parsed.content == 'root = Stack([Text("Hi")])'
    assert parsed.context == {"formState": {"q": "ok"}}
    assert parsed.attributes == {"library": "support@1.2.0"}
    assert parsed.end is True
    assert strip_markers(raw) == 'root = Stack([Text("Hi")])'

    # Streaming holdback of partial marker
    partial = 'root = Stack([])\n]]>openui:con'
    streamed = parse_message(partial, streaming=True)
    assert streamed.content == "root = Stack([])"

    # Last content wins
    retry = "]]>openui:content\nold = Text('a')\n]]>openui:content\nnew = Text('b')\n]]>openui:end"
    assert parse_message(retry).content == "new = Text('b')"
    assert parse_message(retry).end is True


def test_library_extend_and_deterministic_prompt() -> None:
    badge = define_component(
        name="Badge",
        description="Status badge",
        props={"properties": {"text": {"type": "string"}}, "required": ["text"]},
    )
    pct = define_function(
        name="Pct",
        description="Format percentage",
        params={"type": "object", "properties": {"v": {"type": "number"}}, "required": ["v"]},
        fn=lambda args: f"{args['v']}%",
    )
    copy_act = define_action(
        name="Copy",
        description="Copy text",
        params={"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
    )
    ext = BASE_LIB.extend(
        components={"add": [{"component": badge, "slots": ["Stack.children"]}]},
        functions={"add": [pct]},
        actions={"add": [copy_act]},
    )
    assert ext.id is None
    assert "Badge" in ext.components
    assert "Pct" in ext.functions
    assert "Copy" in ext.actions

    opts = PromptOptions(tool_calls=True, bindings=True, edit_mode=True, inline_mode=True, tools=["listTickets"])
    p1 = generate_system_prompt(ext, opts)
    p2 = generate_system_prompt(ext, opts)
    assert p1 == p2
    assert "Badge(" in p1
    assert "@Pct(" in p1
    assert "@Copy(" in p1
    assert "## Edit Mode" in p1
    assert "## Inline Mode" in p1


def test_query_cycle_detection() -> None:
    prog = """
a = Query("toolA", {x: b.val}, {val: 1})
b = Query("toolB", {x: a.val}, {val: 2})
root = Stack([Text(a.val)])
"""
    res = create_parser(BASE_LIB).parse(prog)
    codes = [e.code for e in res.meta.errors]
    assert "query-cycle" in codes


def test_randomized_chunk_streaming_equals_batch() -> None:
    prog = """
$filter = "all"
root = Card("Ops", [header, list_view])
header = Text("Active: " + @Count(tickets.rows))
list_view = Stack(@Each(tickets.rows, "r", Text(r.name)))
tickets = Query("getTickets", {f: $filter}, {rows: [{name: "A"}, {name: "B"}]})
"""
    rng = random.Random(42)
    sp = create_streaming_parser(BASE_LIB)
    i = 0
    while i < len(prog):
        step = rng.randint(1, 6)
        chunk = prog[i : i + step]
        i += step
        r = sp.push(chunk, is_complete=(i >= len(prog)))
        assert r is not None

    stream_res = sp.get_result(True)
    batch_res = create_parser(BASE_LIB).parse(prog)
    assert stream_res.meta.incomplete == batch_res.meta.incomplete
    assert stream_res.meta.unresolved == batch_res.meta.unresolved
    assert stream_res.state_declarations == batch_res.state_declarations
    assert len(stream_res.query_statements) == len(batch_res.query_statements)
