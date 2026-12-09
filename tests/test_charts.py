"""Tests for all 9 OpenUI terminal chart renderers."""

from __future__ import annotations

from openui_lang import ElementNode
from openui_tui.charts import (
    BrailleCanvas,
    render_bar_chart,
    render_horizontal_bar_chart,
    render_line_or_area_chart,
    render_pie_or_radial_chart,
    render_radar_chart,
    render_scatter_chart,
    render_single_stacked_bar_chart,
)


def _series(name: str, vals: list[float]) -> ElementNode:
    return ElementNode(type_name="Series", props={"category": name, "values": vals})


def test_braille_canvas_draws_subpixels() -> None:
    c = BrailleCanvas(10, 4)
    c.draw_line(0, 0, 19, 15, "#f97316")
    lines = c.to_rich_lines()
    assert len(lines) == 4
    assert any(ord(ch) > 0x2800 for ln in lines for ch in ln.plain)


def test_all_nine_charts_render_cleanly() -> None:
    labels = ["Auth", "Pay", "Edge", "Search"]
    s1 = _series("Errors", [12, 34, 8, 19])
    s2 = _series("Warnings", [22, 41, 15, 29])

    assert "Errors" in render_bar_chart(labels, [s1, s2], variant="grouped").plain
    assert "Errors" in render_bar_chart(labels, [s1, s2], variant="stacked").plain
    assert "Errors" in render_horizontal_bar_chart(labels, [s1, s2], variant="grouped").plain
    assert "Errors" in render_horizontal_bar_chart(labels, [s1, s2], variant="stacked").plain
    assert "Errors" in render_line_or_area_chart(labels, [s1, s2], area=False, variant="linear").plain
    assert "Errors" in render_line_or_area_chart(labels, [s1, s2], area=True, variant="step").plain
    assert "Auth" in render_pie_or_radial_chart(labels, [12, 34, 8, 19], variant="donut").plain
    assert "Auth" in render_pie_or_radial_chart(labels, [12, 34, 8, 19], variant="pie", appearance="semiCircular").plain
    assert "Auth" in render_pie_or_radial_chart(labels, [12, 34, 8, 19], radial=True).plain
    assert "Auth" in render_single_stacked_bar_chart(labels, [12, 34, 8, 19]).plain
    assert "Axes:" in render_radar_chart(labels, [s1, s2]).plain

    pts = [ElementNode(type_name="Point", props={"x": i, "y": i * 2}) for i in range(1, 5)]
    ds = [ElementNode(type_name="ScatterSeries", props={"name": "Latency", "points": pts})]
    assert "Latency" in render_scatter_chart(ds, x_label="RPS", y_label="ms").plain


def test_charts_handle_empty_and_zero_data() -> None:
    assert "No chart data" in render_bar_chart([], []).plain
    assert "No chart data" in render_line_or_area_chart([], []).plain
    assert "No chart data" in render_pie_or_radial_chart(["A"], [0]).plain
    assert "No scatter data" in render_scatter_chart([]).plain
