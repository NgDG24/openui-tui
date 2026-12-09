"""OpenUIRenderer — Flicker-free streaming Textual widget hosting RendererRuntime."""

from __future__ import annotations

import asyncio
from typing import Any, Callable

from rich.text import Text
from textual.containers import VerticalScroll
from textual.widgets import Button, Checkbox, Input, RadioSet, Select, Static, Switch, TextArea

from openui_lang import (
    ActionEvent,
    ActionPlan,
    ElementNode,
    Library,
    OpenUIError,
    RendererRuntime,
    ToolProvider,
    merge_statements,
)

from .components import BuildContext, build_widget
from .library import tui_library


class OpenUIRenderer(VerticalScroll):
    """Drop-in Textual widget that parses, streams, evaluates, and renders OpenUI Lang."""

    def __init__(
        self,
        *,
        library: Library | None = None,
        tool_provider: ToolProvider | None = None,
        on_action: Callable[[ActionEvent], Any] | None = None,
        on_errors: Callable[[list[OpenUIError]], Any] | None = None,
        on_state_change: Callable[[], Any] | None = None,
        id: str | None = None,
        classes: str | None = None,
    ) -> None:
        super().__init__(id=id, classes=classes or "oui-renderer")
        self._library = library or tui_library
        self._user_on_action = on_action
        self._user_on_errors = on_errors
        self._user_on_state_change = on_state_change
        self._raw_text = ""
        self._render_errors: list[OpenUIError] = []
        self._last_action_events: list[ActionEvent] = []
        self._field_errors: dict[str, str] = {}
        self._active_tabs: dict[str, int] = {}
        self._build_ctx: BuildContext | None = None
        self._is_rebuilding = False
        self._rebuild_pending = False
        self._rebuild_task: asyncio.Task[None] | None = None

        self.runtime = RendererRuntime(
            library=self._library,
            tool_provider=tool_provider,
            on_action=self._handle_runtime_action,
            on_errors=self._handle_runtime_errors,
            on_update=self._handle_runtime_update,
        )

    def _handle_runtime_action(self, evt: ActionEvent) -> Any:
        self._last_action_events.append(evt)
        if self._user_on_action:
            return self._user_on_action(evt)
        return None

    def _handle_runtime_errors(self, errs: list[OpenUIError]) -> None:
        if self._user_on_errors:
            self._user_on_errors(errs)

    def _handle_runtime_update(self) -> None:
        self._schedule_rebuild()
        if self._user_on_state_change:
            self._user_on_state_change()

    def set_tools(self, tool_provider: ToolProvider | None) -> None:
        self.runtime.set_tools(tool_provider)

    def set_response(self, text: str, *, is_streaming: bool = False) -> None:
        self._raw_text = text
        self._render_errors.clear()
        self.runtime.update(response=text, is_streaming=is_streaming)
        self._schedule_rebuild()
        if self._user_on_state_change:
            self._user_on_state_change()

    def push_chunk(self, chunk: str, *, is_complete: bool = False) -> None:
        self.set_response(self._raw_text + chunk, is_streaming=not is_complete)

    def apply_patch(self, patch_text: str) -> str:
        merged = merge_statements(self._raw_text, patch_text)
        self.set_response(merged, is_streaming=False)
        return merged

    def _schedule_rebuild(self) -> None:
        if not self.is_mounted:
            return
        if self._rebuild_task is not None and not self._rebuild_task.done():
            self._rebuild_pending = True
            return
        try:
            loop = asyncio.get_running_loop()
            self._rebuild_task = loop.create_task(self._rebuild_loop())
        except RuntimeError:
            pass

    async def _rebuild_loop(self) -> None:
        while True:
            self._rebuild_pending = False
            await self._rebuild_once()
            if not self._rebuild_pending:
                break

    async def _rebuild_once(self) -> None:
        if not self.is_mounted:
            return
        self._is_rebuilding = True
        try:
            focused = self.app.focused if self.app else None
            focused_key = getattr(focused, "_oui_key", None) if focused else None
            cursor_pos = getattr(focused, "cursor_position", None) if isinstance(focused, Input) else None

            root_node = self.runtime.evaluated_root
            ctx = BuildContext(
                self.runtime,
                on_action_trigger=self._trigger_from_widget,
                on_render_error=self._render_errors.append,
                field_errors=self._field_errors,
                active_tabs=self._active_tabs,
            )
            self._build_ctx = ctx

            new_widget = None
            if isinstance(root_node, ElementNode):
                new_widget = build_widget(root_node, None, ctx)
            elif self._raw_text.strip():
                new_widget = Static(Text("Streaming OpenUI Lang...", style="#64748b italic"), classes="oui-text")

            await self.remove_children()
            if new_widget is not None:
                await self.mount(new_widget)

            if focused_key:
                for inp in self.query(Input):
                    if getattr(inp, "_oui_key", None) == focused_key:
                        inp.focus()
                        if cursor_pos is not None:
                            inp.cursor_position = min(cursor_pos, len(inp.value))
                        break
        finally:
            self._is_rebuilding = False

    def _trigger_from_widget(self, label: str, form_name: str | None, action: ActionPlan | None) -> None:
        if form_name and self._build_ctx is not None:
            if not self._build_ctx.validate_form(form_name):
                if self._user_on_state_change:
                    self._user_on_state_change()
                return
        asyncio.create_task(self.runtime.trigger_action(label, form_name, action))

    # ── Widget Event Delegation ──────────────────────────────────────────

    def on_button_pressed(self, event: Button.Pressed) -> None:
        btn = event.button
        close_target = getattr(btn, "_oui_close_target", None)
        if close_target:
            event.stop()
            self.runtime.store.set(close_target, False)
            return
        act_info = getattr(btn, "_oui_action", None)
        if act_info is not None:
            event.stop()
            label, form_name, plan = act_info
            self._trigger_from_widget(label, form_name, plan)

    def on_input_changed(self, event: Input.Changed) -> None:
        if self._is_rebuilding:
            return
        setter = getattr(event.input, "_oui_setter", None)
        if setter is not None:
            event.stop()
            prev_cb = self.runtime.store._on_change
            self.runtime.store.set_on_change(None)
            try:
                setter(event.value)
            finally:
                self.runtime.store.set_on_change(prev_cb)
            validator = getattr(event.input, "_oui_validator", None)
            if validator:
                validator()
            self.runtime._schedule_queries()
            if self._user_on_state_change:
                self._user_on_state_change()

    def on_text_area_changed(self, event: TextArea.Changed) -> None:
        if self._is_rebuilding:
            return
        setter = getattr(event.text_area, "_oui_setter", None)
        if setter is not None:
            event.stop()
            prev_cb = self.runtime.store._on_change
            self.runtime.store.set_on_change(None)
            try:
                setter(event.text_area.text)
            finally:
                self.runtime.store.set_on_change(prev_cb)
            if self._user_on_state_change:
                self._user_on_state_change()

    def on_select_changed(self, event: Select.Changed) -> None:
        if self._is_rebuilding:
            return
        setter = getattr(event.select, "_oui_setter", None)
        if setter is not None:
            event.stop()
            setter(None if event.value == Select.BLANK else event.value)

    def on_checkbox_changed(self, event: Checkbox.Changed) -> None:
        if self._is_rebuilding:
            return
        info = getattr(event.checkbox, "_oui_group_update", None)
        if info is not None:
            event.stop()
            state_map, key, setter = info
            if state_map.get(key) == event.value:
                return
            state_map[key] = event.value
            setter(dict(state_map))

    def on_switch_changed(self, event: Switch.Changed) -> None:
        if self._is_rebuilding:
            return
        info = getattr(event.switch, "_oui_group_update", None)
        if info is not None:
            event.stop()
            state_map, key, setter = info
            if state_map.get(key) == event.value:
                return
            state_map[key] = event.value
            setter(dict(state_map))

    def on_radio_set_changed(self, event: RadioSet.Changed) -> None:
        if self._is_rebuilding:
            return
        info = getattr(event.radio_set, "_oui_radio", None)
        if info is not None:
            event.stop()
            vals, setter = info
            if 0 <= event.index < len(vals):
                setter(vals[event.index])

    def on_unmount(self) -> None:
        if self._rebuild_task and not self._rebuild_task.done():
            self._rebuild_task.cancel()
        self.runtime.unmount()
