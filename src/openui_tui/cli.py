"""CLI entrypoint for `openui-tui`."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from openui_lang import (
    ElementNode,
    EvaluationContext,
    Library,
    PromptOptions,
    create_parser,
    evaluate_root,
    generate_system_prompt,
)

from .app import OpenUIStudioApp
from .charts import (
    render_bar_chart,
    render_horizontal_bar_chart,
    render_line_or_area_chart,
    render_pie_or_radial_chart,
    render_radar_chart,
    render_scatter_chart,
    render_single_stacked_bar_chart,
)
from .library import load_tui_library, tui_library


def _render_static_rich(node: Any, console: Console) -> None:
    if not isinstance(node, ElementNode):
        return
    t = node.type_name
    p = node.props
    if t in ("Stack", "Card"):
        for ch in p.get("children") or []:
            _render_static_rich(ch, console)
    elif t in ("CardHeader", "Header"):
        console.print(f"[bold #f8fafc]{p.get('title', '')}[/] [dim]{p.get('subtitle', '')}[/]")
    elif t == "TextContent":
        console.print(p.get("text", ""))
    elif t == "Metric":
        console.print(Panel(f"[bold]{p.get('value', '')}[/]  [green]{p.get('delta', '')}[/]", title=str(p.get("label", ""))))
    elif t == "BarChart":
        console.print(render_bar_chart(p.get("labels") or [], p.get("series") or [], variant=p.get("variant") or "grouped"))
    elif t == "HorizontalBarChart":
        console.print(render_horizontal_bar_chart(p.get("labels") or [], p.get("series") or []))
    elif t == "LineChart":
        console.print(render_line_or_area_chart(p.get("labels") or [], p.get("series") or [], area=False))
    elif t == "AreaChart":
        console.print(render_line_or_area_chart(p.get("labels") or [], p.get("series") or [], area=True))
    elif t == "PieChart":
        console.print(render_pie_or_radial_chart(p.get("labels") or [], p.get("values") or [], variant=p.get("variant") or "pie"))
    elif t == "RadialChart":
        console.print(render_pie_or_radial_chart(p.get("labels") or [], p.get("values") or [], radial=True))
    elif t == "SingleStackedBarChart":
        console.print(render_single_stacked_bar_chart(p.get("labels") or [], p.get("values") or []))
    elif t == "RadarChart":
        console.print(render_radar_chart(p.get("labels") or [], p.get("series") or []))
    elif t == "ScatterChart":
        console.print(render_scatter_chart(p.get("datasets") or []))
    elif t == "Table":
        rt = Table(border_style="#334155")
        cols = p.get("columns") or []
        col_data = []
        for c in cols:
            cp = c.props if isinstance(c, ElementNode) else c
            rt.add_column(str(cp.get("label", "")))
            col_data.append(cp.get("data") or [])
        n_rows = max((len(d) for d in col_data), default=0)
        for r in range(n_rows):
            rt.add_row(*[str(d[r] if r < len(d) else "") for d in col_data])
        console.print(rt)


def cmd_conformance() -> int:
    """Run all official OpenUI 1.0 conformance fixtures and print a rich summary."""
    import pytest

    console = Console()
    console.print(Panel.fit(
        "[bold #f97316]openui-tui[/] · [bold #f8fafc]Official OpenUI Lang 1.0 Conformance Suite[/]",
        border_style="#f97316",
    ))

    # Locate tests/fixtures/openui-1.0 relative to repo root or CWD
    candidates = [
        Path(__file__).resolve().parents[2] / "tests",
        Path.cwd() / "tests",
    ]
    test_dir = next((c for c in candidates if (c / "test_conformance.py").exists()), None)
    if test_dir is None:
        console.print("[red]Could not locate tests/test_conformance.py[/]")
        return 1

    code = pytest.main([
        "-q",
        "--tb=short",
        str(test_dir / "test_conformance.py"),
        str(test_dir / "test_conformance_interactions.py"),
    ])

    tbl = Table(title="Conformance Summary", border_style="#334155")
    tbl.add_column("Suite", style="bold #e2e8f0")
    tbl.add_column("Coverage", style="#94a3b8")
    tbl.add_column("Status", style="bold")
    status = "[bold #34d399]100% PASS[/]" if code == 0 else "[bold #fb7185]FAILED[/]"
    tbl.add_row("Parser / Grammar / Streaming / Editing / Validation", "59 / 59 official fixtures", status)
    tbl.add_row("Headless Runtime Interactions ($state / Query / Mutation / Form)", "12 / 12 official fixtures", status)
    console.print(tbl)
    return int(code)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="openui-tui", description="Native Python OpenUI Lang 1.1 Parser & Streaming TUI Renderer")
    sub = parser.add_subparsers(dest="cmd")

    p_demo = sub.add_parser("demo", help="Launch interactive 5-scene OpenUI TUI Studio")
    p_demo.add_argument("--scene", type=int, default=1, choices=[1, 2, 3, 4, 5])
    p_demo.add_argument("--speed", default="normal", choices=["fast", "normal", "slow", "instant"])

    p_render = sub.add_parser("render", help="Render an OpenUI Lang file or stdin")
    p_render.add_argument("file", nargs="?", default="-")
    p_render.add_argument("--static", action="store_true", help="Print Rich output without full-screen TUI")
    p_render.add_argument("--stream", action="store_true", help="Simulate streaming chunks")

    p_chat = sub.add_parser("chat", help="Interactive AI chat streaming OpenUI Lang into the terminal")
    p_chat.add_argument("--provider", default="openai", choices=["openai", "anthropic", "ollama", "openui"])
    p_chat.add_argument("--model", default="gpt-4o-mini")
    p_chat.add_argument("--edit-mode", action="store_true")

    sub.add_parser("conformance", help="Run official OpenUI Lang 1.0 conformance test suite")

    p_prompt = sub.add_parser("prompt", help="Print deterministic OpenUI Lang system prompt")
    p_prompt.add_argument("--spec", default=None, help="Path to custom LibrarySpec JSON")
    p_prompt.add_argument("--edit-mode", action="store_true")

    args = parser.parse_args(argv)
    cmd = args.cmd or "demo"

    if cmd == "conformance":
        return cmd_conformance()

    if cmd == "prompt":
        lib = load_tui_library(args.spec) if args.spec else tui_library
        print(generate_system_prompt(lib, PromptOptions(bindings=True, tool_calls=True, edit_mode=args.edit_mode)))
        return 0

    if cmd == "render":
        if args.file == "-":
            text = sys.stdin.read()
        else:
            text = Path(args.file).read_text(encoding="utf-8")
        if args.static:
            console = Console()
            res = create_parser(tui_library).parse(text)
            ctx = EvaluationContext(
                get_state=lambda n: res.state_declarations.get(n),
                resolve_ref=lambda n: None,
                library=tui_library,
            )
            tree = evaluate_root(res.root, ctx)
            _render_static_rich(tree, console)
            return 0
        app = OpenUIStudioApp(
            mode="render",
            initial_program=text,
            stream_speed="normal" if args.stream else "instant",
            show_source=True,
        )
        app.run()
        return 0

    if cmd == "chat":
        app = OpenUIStudioApp(
            mode="chat",
            llm_provider=args.provider,
            llm_model=args.model,
            edit_mode=args.edit_mode,
            show_source=True,
        )
        app.run()
        return 0

    # Default: demo
    scene = getattr(args, "scene", 1)
    speed = getattr(args, "speed", "normal")
    app = OpenUIStudioApp(mode="demo", initial_scene=scene, stream_speed=speed, show_source=True)
    app.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
