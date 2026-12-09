"""Headless Textual Pilot tests for OpenUIStudioApp, OpenUIRenderer, and CLI."""

from __future__ import annotations

import asyncio
import subprocess
import sys

import pytest
from textual.widgets import Button, Input

from openui_tui.app import OpenUIStudioApp
from openui_tui.cli import main as cli_main
from openui_tui.renderer import OpenUIRenderer


async def _settle(pilot, renderer: OpenUIRenderer) -> None:
    for _ in range(4):
        await pilot.pause(0.03)
        await renderer.runtime.settled()
        if renderer._rebuild_task is not None and not renderer._rebuild_task.done():
            await renderer._rebuild_task
        await pilot.pause(0.02)


@pytest.mark.asyncio
async def test_scene_1_streaming_and_reactive_filters() -> None:
    app = OpenUIStudioApp(mode="demo", initial_scene=1, stream_speed="fast")
    async with app.run_test(size=(148, 42)) as pilot:
        renderer = app.query_one("#main-renderer", OpenUIRenderer)
        # Wait for stream to complete
        for _ in range(30):
            if app._stream_task is not None and app._stream_task.done():
                break
            await pilot.pause(0.05)
        await _settle(pilot, renderer)

        assert renderer.runtime.all_errors == []
        assert renderer.runtime.store.get("$region") == "ALL"

        # Click US-EAST filter button
        us_btn = next(b for b in renderer.query(Button) if "US-EAST" in str(b.label))
        us_btn.press()
        await _settle(pilot, renderer)
        assert renderer.runtime.store.get("$region") == "US-EAST"


@pytest.mark.asyncio
async def test_scene_2_form_validation_and_mutation() -> None:
    app = OpenUIStudioApp(mode="demo", initial_scene=2, stream_speed="instant")
    async with app.run_test(size=(148, 42)) as pilot:
        renderer = app.query_one("#main-renderer", OpenUIRenderer)
        await _settle(pilot, renderer)

        # Submit with empty title -> blocked by validation
        submit_btn = next(b for b in renderer.query(Button) if "Create Ticket" in str(b.label))
        submit_btn.press()
        await _settle(pilot, renderer)
        assert renderer.runtime.mutations["createMut"].status == "idle"
        assert len(renderer._field_errors) >= 1

        # Fill valid title and submit -> mutation runs and fires @ToAssistant
        inputs = list(renderer.query(Input))
        inputs[1].value = "API 502 gateway errors"
        await pilot.pause(0.02)
        submit_btn = next(b for b in renderer.query(Button) if "Create Ticket" in str(b.label))
        submit_btn.press()
        await pilot.pause(0.35)
        await _settle(pilot, renderer)
        assert renderer.runtime.mutations["createMut"].status == "success"
        assert any(e.get("type") == "continue_conversation" for e in app._action_logs)


@pytest.mark.asyncio
async def test_scene_3_edit_patch_preserves_state() -> None:
    app = OpenUIStudioApp(mode="demo", initial_scene=3, stream_speed="instant")
    async with app.run_test(size=(148, 42)) as pilot:
        renderer = app.query_one("#main-renderer", OpenUIRenderer)
        await _settle(pilot, renderer)

        inp = renderer.query_one(Input)
        inp.value = "Custom operator note 99"
        await pilot.pause(0.02)

        await app.action_apply_patch()
        await _settle(pilot, renderer)

        assert renderer.runtime.store.get("$note") == "Custom operator note 99"
        assert "alert" not in renderer.runtime.parse_result.statements
        assert "AreaChart" in renderer._raw_text


@pytest.mark.asyncio
async def test_scene_4_error_recovery_and_scene_5_telemetry() -> None:
    app = OpenUIStudioApp(mode="demo", initial_scene=4, stream_speed="instant", show_inspector=True)
    async with app.run_test(size=(148, 42)) as pilot:
        renderer = app.query_one("#main-renderer", OpenUIRenderer)
        await _settle(pilot, renderer)

        codes = {e.code for e in renderer.runtime.all_errors}
        assert "unknown-component" in codes
        assert "type-mismatch" in codes
        assert "missing-required" in codes
        assert renderer.runtime.evaluated_root is not None

        # Switch to Scene 5 Telemetry
        await app.action_select_scene(5)
        await _settle(pilot, renderer)
        assert renderer.runtime.queries["stats"].has_data is True


def test_cli_prompt_and_static_render(capsys) -> None:
    assert cli_main(["prompt"]) == 0
    out = capsys.readouterr().out
    assert "OpenUI Lang Syntax Rules" in out
    assert "BarChart(" in out


@pytest.mark.asyncio
async def test_stream_all_scenes_and_rapid_switching() -> None:
    app = OpenUIStudioApp(mode="demo", initial_scene=1, stream_speed="normal")
    async with app.run_test(size=(120, 30)) as pilot:
        await pilot.pause(0.3)
        await pilot.press("2")
        for _ in range(40):
            if app._stream_task is not None and app._stream_task.done():
                break
            await pilot.pause(0.08)
        renderer = app.query_one("#main-renderer", OpenUIRenderer)
        await _settle(pilot, renderer)
        assert app._scene_idx == 2
        for key, expected_idx in (("3", 3), ("4", 4), ("5", 5), ("1", 1), ("2", 2)):
            await pilot.press(key)
            await pilot.pause(0.15)
            assert app._scene_idx == expected_idx
