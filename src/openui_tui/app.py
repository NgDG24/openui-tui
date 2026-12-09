"""OpenUIStudioApp — Split-pane streaming OpenUI Lang TUI Studio, Demo, & Chat app."""

from __future__ import annotations

import asyncio
import json
from typing import Any

from rich.syntax import Syntax
from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Button, Input, Static, TextArea

from openui_lang import (
    ActionEvent,
    OpenUIError,
    PromptOptions,
    generate_system_prompt,
)

from .demos import DEMO_SCENES, DemoScene
from .library import tui_library
from .llm import stream_openui_completion
from .renderer import OpenUIRenderer


class OpenUIStudioApp(App[None]):
    """Interactive OpenUI Lang 1.1 Terminal Studio."""

    CSS_PATH = "app.tcss"
    TITLE = "openui-tui — Burn The Chat"

    BINDINGS = [
        Binding("1", "select_scene(1)", "Scene 1", show=False),
        Binding("2", "select_scene(2)", "Scene 2", show=False),
        Binding("3", "select_scene(3)", "Scene 3", show=False),
        Binding("4", "select_scene(4)", "Scene 4", show=False),
        Binding("5", "select_scene(5)", "Scene 5", show=False),
        Binding("r", "replay_stream", "Replay Stream"),
        Binding("p", "apply_patch", "Apply Patch"),
        Binding("f1", "toggle_source", "Toggle Source"),
        Binding("f2", "toggle_inspector", "Toggle Inspector"),
        Binding("q", "quit", "Quit"),
    ]

    def __init__(
        self,
        *,
        mode: str = "demo",  # demo | render | chat
        initial_scene: int = 1,
        stream_speed: str = "normal",  # fast | normal | slow | instant
        initial_program: str = "",
        show_source: bool = True,
        show_inspector: bool = False,
        llm_provider: str = "openai",
        llm_model: str = "gpt-4o-mini",
        edit_mode: bool = False,
    ) -> None:
        super().__init__()
        self._mode = mode
        self._scene_idx = max(1, min(len(DEMO_SCENES), initial_scene))
        self._stream_speed = stream_speed
        self._initial_program = initial_program
        self._show_source = show_source
        self._show_inspector = show_inspector
        self._llm_provider = llm_provider
        self._llm_model = llm_model
        self._edit_mode = edit_mode

        self._stream_task: asyncio.Task[None] | None = None
        self._source_text = ""
        self._action_logs: list[ActionEvent] = []
        self._latest_errors: list[OpenUIError] = []
        self._chat_history: list[dict[str, str]] = []
        self._scene_btns: dict[int, Button] = {}

    def compose(self) -> ComposeResult:
        with Horizontal(id="topbar"):
            yield Static("◆ openui-tui", id="brand")
            with Horizontal(id="scene-tabs"):
                if self._mode == "demo":
                    for sc in DEMO_SCENES:
                        cls = "scene-btn scene-btn-active" if sc.id == self._scene_idx else "scene-btn"
                        btn = Button(sc.title, classes=cls)
                        btn._oui_scene_id = sc.id  # type: ignore[attr-defined]
                        self._scene_btns[sc.id] = btn
                        yield btn
                elif self._mode == "chat":
                    yield Static(f"Chat Studio · {self._llm_provider}/{self._llm_model}", id="chat-mode-lbl")
                else:
                    yield Static("OpenUI Lang Pipe Renderer", id="render-mode-lbl")
            yield Static("● LIVE", id="status-pill")
            yield Static("-67% tokens vs JSON", id="token-badge")

        with Horizontal(id="workspace"):
            with Vertical(id="source-pane"):
                yield Static("OpenUI Lang Stream", id="source-header")
                with VerticalScroll(id="source-scroll"):
                    yield Static("", id="source-code")
            with Vertical(id="render-pane"):
                yield OpenUIRenderer(
                    id="main-renderer",
                    on_action=self._on_renderer_action,
                    on_errors=self._on_renderer_errors,
                    on_state_change=self._refresh_inspector,
                )

        with Vertical(id="inspector-pane"):
            yield Static("Inspector: $state · Queries · Actions · Errors", id="inspector-header")
            with VerticalScroll(id="inspector-body"):
                yield Static("", id="inspector-content")

        if self._mode == "chat":
            with Horizontal(id="chat-bar"):
                yield Input(placeholder="Ask AI to build an interface (Enter to stream)...", id="chat-input")

        footer_txt = (
            "[1-5] Scenes  [R] Replay Stream  [P] Edit Patch  [F1] Source  [F2] Inspector  [Q] Quit"
            if self._mode == "demo"
            else "[F1] Source  [F2] Inspector  [Q] Quit"
        )
        yield Static(footer_txt, id="footer-bar")

    def on_mount(self) -> None:
        self.query_one("#source-pane").display = self._show_source
        self.query_one("#inspector-pane").display = self._show_inspector
        if self._mode == "demo":
            self.load_scene(self._scene_idx, stream=(self._stream_speed != "instant"))
        elif self._mode == "render":
            self._run_program(self._initial_program, stream=(self._stream_speed != "instant"))
        elif self._mode == "chat":
            self.query_one("#chat-input", Input).focus()

    def _on_renderer_action(self, evt: ActionEvent) -> None:
        self._action_logs.append(evt)
        self._refresh_inspector()
        if self._mode == "chat" and evt.get("type") == "continue_conversation":
            msg = evt.get("humanFriendlyMessage") or ""
            ctx = (evt.get("params") or {}).get("context")
            fs = evt.get("formState")
            user_prompt = f"{msg}\ncontext and form values = {json.dumps([msg, fs, ctx])}"
            asyncio.create_task(self._send_chat_prompt(user_prompt))

    def _on_renderer_errors(self, errs: list[OpenUIError]) -> None:
        self._latest_errors = list(errs)
        self._refresh_inspector()

    def _refresh_inspector(self) -> None:
        if not self.is_mounted:
            return
        try:
            renderer = self.query_one("#main-renderer", OpenUIRenderer)
            insp = self.query_one("#inspector-content", Static)
        except Exception:
            return
        rt = renderer.runtime
        state_snap = rt.store.snapshot()
        q_info = {
            qid: {"tool": qe.tool_name, "hasData": qe.has_data, "loading": qe.loading, "error": qe.error}
            for qid, qe in rt.queries.items()
        }
        m_info = {
            mid: {"status": me.status, "error": me.error}
            for mid, me in rt.mutations.items()
        }
        err_list = [e.to_dict() for e in rt.all_errors]
        txt = Text()
        txt.append("$state: ", style="bold #38bdf8")
        txt.append(json.dumps(state_snap, default=str) + "\n", style="#cbd5e1")
        if q_info or m_info:
            txt.append("queries/mutations: ", style="bold #34d399")
            txt.append(json.dumps({"queries": q_info, "mutations": m_info}, default=str) + "\n", style="#cbd5e1")
        if self._action_logs:
            txt.append("last event: ", style="bold #fbbf24")
            txt.append(json.dumps(self._action_logs[-1], default=str) + "\n", style="#cbd5e1")
        if err_list:
            txt.append(f"errors ({len(err_list)}): ", style="bold #fb7185")
            txt.append(json.dumps(err_list, default=str), style="#fda4af")
        else:
            txt.append("errors: ", style="bold #34d399")
            txt.append("0 (clean)", style="#34d399")
        insp.update(txt)

    def _update_source_view(self, text: str, *, streaming: bool = False) -> None:
        if not self.is_mounted:
            return
        self._source_text = text
        hdr = f"OpenUI Lang Stream ({len(text)} chars)" if streaming else f"OpenUI Lang ({len(text)} chars)"
        try:
            self.query_one("#source-header", Static).update(hdr)
            self.query_one("#source-code", Static).update(
                Syntax(text or "// waiting...", "python", theme="monokai", word_wrap=True)
            )
            scroll = self.query_one("#source-scroll", VerticalScroll)
            scroll.scroll_end(animate=False)
        except Exception:
            pass

    def load_scene(self, scene_id: int, *, stream: bool = True) -> None:
        self._scene_idx = scene_id
        scene = next((s for s in DEMO_SCENES if s.id == scene_id), DEMO_SCENES[0])
        for sid, btn in self._scene_btns.items():
            btn.set_class(sid == scene.id, "scene-btn-active")

        renderer = self.query_one("#main-renderer", OpenUIRenderer)
        tools = scene.tools_factory() if scene.tools_factory else {}
        renderer.set_tools(tools)
        self._action_logs.clear()
        self._latest_errors.clear()
        self._run_program(scene.program, stream=stream)

    def _run_program(self, program: str, *, stream: bool) -> None:
        if self._stream_task and not self._stream_task.done():
            self._stream_task.cancel()
        renderer = self.query_one("#main-renderer", OpenUIRenderer)
        if not stream:
            self.query_one("#status-pill", Static).update(Text("● LIVE", style="bold #34d399"))
            self._update_source_view(program, streaming=False)
            renderer.set_response(program, is_streaming=False)
            return
        self._stream_task = asyncio.create_task(self._stream_text(program))

    async def _stream_text(self, program: str) -> None:
        renderer = self.query_one("#main-renderer", OpenUIRenderer)
        pill = self.query_one("#status-pill", Static)
        pill.update(Text("● STREAMING", style="bold #f97316"))

        delay = {"fast": 0.015, "normal": 0.025, "slow": 0.05}.get(self._stream_speed, 0.025)
        chunk_size = 36 if self._stream_speed == "fast" else 24
        buf = ""
        step = 0
        for i in range(0, len(program), chunk_size):
            chunk = program[i : i + chunk_size]
            buf += chunk
            step += 1
            is_last = (i + chunk_size) >= len(program)
            self._update_source_view(buf, streaming=not is_last)
            if is_last or "\n" in chunk or step % 2 == 0:
                renderer.set_response(buf, is_streaming=not is_last)
            if not is_last:
                await asyncio.sleep(delay)

        pill.update(Text("● LIVE", style="bold #34d399"))

    async def action_select_scene(self, scene_id: int) -> None:
        if isinstance(self.focused, (Input, TextArea)):
            return
        if self._mode == "demo":
            self.load_scene(scene_id, stream=(self._stream_speed != "instant"))

    async def action_replay_stream(self) -> None:
        if isinstance(self.focused, (Input, TextArea)):
            return
        if self._mode == "demo":
            self.load_scene(self._scene_idx, stream=True)

    async def action_apply_patch(self) -> None:
        if isinstance(self.focused, (Input, TextArea)):
            return
        if self._mode != "demo":
            return
        scene = next((s for s in DEMO_SCENES if s.id == self._scene_idx), None)
        if scene and scene.patch:
            renderer = self.query_one("#main-renderer", OpenUIRenderer)
            merged = renderer.apply_patch(scene.patch)
            self._update_source_view(merged, streaming=False)
            self.query_one("#status-pill", Static).update(Text("● PATCHED", style="bold #fbbf24"))

    async def action_quit(self) -> None:
        if isinstance(self.focused, (Input, TextArea)):
            return
        self.exit()

    def action_toggle_source(self) -> None:
        pane = self.query_one("#source-pane")
        pane.display = not pane.display

    def action_toggle_inspector(self) -> None:
        pane = self.query_one("#inspector-pane")
        pane.display = not pane.display
        if pane.display:
            self._refresh_inspector()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        sid = getattr(event.button, "_oui_scene_id", None)
        if sid is not None:
            event.stop()
            self.load_scene(sid, stream=(self._stream_speed != "instant"))

    async def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id == "chat-input" and event.value.strip():
            prompt = event.value.strip()
            event.input.value = ""
            await self._send_chat_prompt(prompt)

    async def _send_chat_prompt(self, user_text: str) -> None:
        renderer = self.query_one("#main-renderer", OpenUIRenderer)
        pill = self.query_one("#status-pill", Static)
        pill.update(Text("● THINKING", style="bold #f97316"))

        sys_prompt = generate_system_prompt(
            tui_library,
            PromptOptions(tool_calls=False, bindings=True, edit_mode=self._edit_mode),
        )
        msg_content = user_text
        if self._edit_mode and self._source_text.strip():
            msg_content = f"Current OpenUI Lang:\n```\n{self._source_text}\n```\n\nRequest: {user_text}"
        self._chat_history.append({"role": "user", "content": msg_content})

        buf = ""
        try:
            async for chunk in stream_openui_completion(
                provider=self._llm_provider,
                model=self._llm_model,
                system_prompt=sys_prompt,
                messages=self._chat_history,
            ):
                buf += chunk
                self._update_source_view(buf, streaming=True)
                if not self._edit_mode:
                    renderer.set_response(buf, is_streaming=True)
            if self._edit_mode and self._source_text.strip():
                merged = renderer.apply_patch(buf)
                self._update_source_view(merged, streaming=False)
            else:
                renderer.set_response(buf, is_streaming=False)
                self._update_source_view(buf, streaming=False)
            self._chat_history.append({"role": "assistant", "content": buf})
            pill.update(Text("● LIVE", style="bold #34d399"))
        except Exception as exc:
            pill.update(Text("● ERROR", style="bold #fb7185"))
            renderer.set_response(
                f'root = Callout("error", "LLM Error", {json.dumps(str(exc))})',
                is_streaming=False,
            )
