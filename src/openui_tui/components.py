"""Native Textual widget builders for all 62 OpenUI Lang components."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any, Callable

from rich.markdown import Markdown as RichMarkdown
from rich.syntax import Syntax
from rich.table import Table as RichTable
from rich.text import Text
from textual.containers import Horizontal, Vertical
from textual.widgets import (
    Button,
    Checkbox,
    Collapsible,
    Input,
    Label,
    RadioButton,
    RadioSet,
    Rule,
    Select,
    Static,
    Switch,
    TextArea,
)
from textual.widget import Widget

from openui_lang import (
    ActionPlan,
    ElementNode,
    OpenUIError,
    ReactiveBinding,
    RendererRuntime,
    parse_structured_rules,
    to_js_string,
    validate_field,
)

from .charts import (
    render_bar_chart,
    render_horizontal_bar_chart,
    render_line_or_area_chart,
    render_pie_or_radial_chart,
    render_radar_chart,
    render_scatter_chart,
    render_single_stacked_bar_chart,
)


@dataclass
class FormScope:
    name: str | None
    validators: list[Callable[[], str | None]] = field(default_factory=list)


class BuildContext:
    def __init__(
        self,
        runtime: RendererRuntime,
        *,
        on_action_trigger: Callable[[str, str | None, ActionPlan | None], Any],
        on_render_error: Callable[[OpenUIError], None],
        field_errors: dict[str, str] | None = None,
        active_tabs: dict[str, int] | None = None,
        debug_unknown: bool = True,
    ) -> None:
        self.runtime = runtime
        self.on_action_trigger = on_action_trigger
        self.on_render_error = on_render_error
        self.field_errors = field_errors if field_errors is not None else {}
        self.active_tabs = active_tabs if active_tabs is not None else {}
        self.debug_unknown = debug_unknown
        self.form_scopes: dict[str, FormScope] = {}

    def get_scope(self, form_name: str | None) -> FormScope:
        key = form_name or "__page__"
        if key not in self.form_scopes:
            self.form_scopes[key] = FormScope(name=form_name)
        return self.form_scopes[key]

    def validate_form(self, form_name: str | None) -> bool:
        scope = self.form_scopes.get(form_name or "__page__")
        if not scope:
            return True
        ok = True
        for fn in scope.validators:
            if fn() is not None:
                ok = False
        return ok


def _el_prop(node: Any, key: str, default: Any = None) -> Any:
    if isinstance(node, ElementNode):
        return node.props.get(key, default)
    if isinstance(node, dict):
        return (node.get("props") or node).get(key, default)
    return default


def _resolve_field_binding(
    raw_value: Any,
    form_name: str | None,
    field_name: str,
    comp_type: str,
    runtime: RendererRuntime,
) -> tuple[Any, Callable[[Any], None], bool]:
    """Return (current_value, setter, is_reactive_binding)."""
    if isinstance(raw_value, ReactiveBinding):
        target = raw_value.target
        cur = runtime.store.get(target)
        return cur, (lambda val, t=target: runtime.store.set(t, val)), True
    cur = runtime.store.get_field(form_name, field_name)
    if cur is None and raw_value is not None:
        cur = raw_value
        runtime.store.set_field(form_name, comp_type, field_name, cur, notify=False)
    return cur, (lambda val, fn=form_name, ct=comp_type, fld=field_name: runtime.store.set_field(fn, ct, fld, val)), False


def _render_children(items: Any, form_name: str | None, ctx: BuildContext) -> list[Widget]:
    if items is None:
        return []
    if not isinstance(items, list):
        items = [items]
    widgets: list[Widget] = []
    for item in items:
        if item is None:
            continue
        if isinstance(item, list):
            widgets.extend(_render_children(item, form_name, ctx))
        elif isinstance(item, ElementNode):
            w = build_widget(item, form_name, ctx)
            if w is not None:
                widgets.append(w)
        else:
            s = to_js_string(item)
            if s:
                widgets.append(Static(Text(s, style="#e2e8f0"), classes="oui-text"))
    return widgets


class SliderWidget(Horizontal):
    """Interactive terminal slider with -/+ buttons and progress bar."""

    def __init__(
        self,
        *,
        value: float,
        min_v: float,
        max_v: float,
        step: float,
        on_change: Callable[[list[float]], None],
        label_text: str = "",
    ) -> None:
        super().__init__(classes="oui-slider-row")
        self._val = max(min_v, min(max_v, value))
        self._min = min_v
        self._max = max_v if max_v > min_v else min_v + 1.0
        self._step = step if step > 0 else 1.0
        self._on_change = on_change
        self._label_text = label_text
        self._bar = Static(self._render_bar(), classes="oui-slider-bar")

    def compose(self):
        yield Button("−", classes="oui-slider-btn oui-slider-dec")
        yield self._bar
        yield Button("+", classes="oui-slider-btn oui-slider-inc")

    def _render_bar(self) -> Text:
        frac = (self._val - self._min) / (self._max - self._min)
        w = 10
        filled = round(frac * w)
        t = Text()
        if self._label_text:
            t.append(f"{self._label_text} ", style="#cbd5e1")
        t.append("━" * filled, style="#f97316")
        t.append("●", style="bold #fbbf24")
        t.append("─" * max(0, w - filled), style="#334155")
        v_str = str(int(self._val)) if self._val.is_integer() else f"{self._val:.1f}"
        t.append(f" {v_str}", style="bold #f8fafc")
        return t

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        if event.button.has_class("oui-slider-dec"):
            self._val = max(self._min, self._val - self._step)
        elif event.button.has_class("oui-slider-inc"):
            self._val = min(self._max, self._val + self._step)
        self._bar.update(self._render_bar())
        self._on_change([int(self._val) if self._val.is_integer() else self._val])


class OpenUITabsWidget(Vertical):
    """Flicker-free interactive Tabs widget compatible with Textual 8.2.8."""

    def __init__(
        self,
        tabs: list[tuple[str, list[Widget]]],
        *,
        stmt_key: str,
        active_tabs: dict[str, int],
    ) -> None:
        super().__init__(classes="oui-tabs")
        self._tabs = tabs
        self._stmt_key = stmt_key
        self._active_tabs = active_tabs
        self._idx = min(active_tabs.get(stmt_key, 0), max(0, len(tabs) - 1))
        self._tab_btns: list[Button] = []
        self._panes: list[Vertical] = []

    def compose(self):
        with Horizontal(classes="oui-tabs-bar"):
            for i, (title, _) in enumerate(self._tabs):
                cls = "oui-tab-btn oui-tab-active" if i == self._idx else "oui-tab-btn"
                btn = Button(title, classes=cls)
                btn._oui_tab_idx = i  # type: ignore[attr-defined]
                self._tab_btns.append(btn)
                yield btn
        for i, (_, widgets) in enumerate(self._tabs):
            pane = Vertical(*widgets, classes="oui-tab-pane")
            pane.display = (i == self._idx)
            self._panes.append(pane)
            yield pane

    def on_button_pressed(self, event: Button.Pressed) -> None:
        tab_idx = getattr(event.button, "_oui_tab_idx", None)
        if tab_idx is not None and event.button in self._tab_btns:
            event.stop()
            self._idx = tab_idx
            self._active_tabs[self._stmt_key] = tab_idx
            for i, btn in enumerate(self._tab_btns):
                btn.set_class(i == tab_idx, "oui-tab-active")
            for i, pane in enumerate(self._panes):
                pane.display = (i == tab_idx)


class ResponsiveChart(Static):
    """Chart widget that dynamically scales to its container width."""

    def __init__(self, render_fn: Callable[[int], Text]) -> None:
        super().__init__(render_fn(32), classes="oui-chart")
        self._render_fn = render_fn

    def on_mount(self) -> None:
        w = self.content_size.width or self.size.width
        if w > 0:
            self.update(self._render_fn(max(20, w)))

    def on_resize(self, event: Any) -> None:
        w = self.content_size.width or event.size.width
        if w > 0:
            self.update(self._render_fn(max(20, w)))


class CarouselWidget(Vertical):
    """Interactive slide carousel with Prev/Next controls using display toggles."""

    def __init__(self, slides: list[list[Widget]], *, variant: str = "card") -> None:
        super().__init__(classes=f"oui-card oui-card-{variant}")
        self._slides = slides or [[]]
        self._idx = 0
        self._slide_boxes: list[Vertical] = []
        self._status = Static("", classes="oui-carousel-status")

    def compose(self):
        for i, widgets in enumerate(self._slides):
            box = Vertical(*widgets, classes="oui-stack-col")
            box.display = (i == 0)
            self._slide_boxes.append(box)
            yield box
        with Horizontal(classes="oui-stack-row oui-carousel-nav"):
            yield Button("◀ Prev", classes="oui-btn-secondary oui-carousel-prev")
            yield self._status
            yield Button("Next ▶", classes="oui-btn-secondary oui-carousel-next")

    def on_mount(self) -> None:
        self._sync()

    def _sync(self) -> None:
        for i, box in enumerate(self._slide_boxes):
            box.display = (i == self._idx)
        self._status.update(Text(f"Slide {self._idx + 1} / {len(self._slides)}", style="#94a3b8"))

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.has_class("oui-carousel-prev"):
            event.stop()
            self._idx = (self._idx - 1) % len(self._slides)
            self._sync()
        elif event.button.has_class("oui-carousel-next"):
            event.stop()
            self._idx = (self._idx + 1) % len(self._slides)
            self._sync()


def build_widget(node: ElementNode, form_name: str | None, ctx: BuildContext) -> Widget | None:
    """Build a Textual Widget for an evaluated ElementNode, wrapped in an error boundary."""
    try:
        return _build_widget_inner(node, form_name, ctx)
    except Exception as exc:
        ctx.on_render_error(
            OpenUIError(
                source="runtime",
                code="render-error",
                message=f"Failed to render {node.type_name}: {exc}",
                statement_id=node.statement_id,
                component=node.type_name,
            )
        )
        return Static(Text(f"[render error: {node.type_name}]", style="#f87171"), classes="oui-callout-error")


def _build_widget_inner(node: ElementNode, form_name: str | None, ctx: BuildContext) -> Widget | None:
    t = node.type_name
    p = node.props

    # ── Layout Containers ────────────────────────────────────────────────
    if t == "Stack":
        direction = p.get("direction") or "column"
        children = _render_children(p.get("children"), form_name, ctx)
        cls = "oui-stack-row" if direction == "row" else "oui-stack-col"
        gap = p.get("gap")
        if gap:
            cls += f" oui-gap-{gap}"
        box = Horizontal(*children, classes=cls) if direction == "row" else Vertical(*children, classes=cls)
        return box

    if t == "Card":
        variant = p.get("variant") or "card"
        direction = p.get("direction") or "column"
        children = _render_children(p.get("children"), form_name, ctx)
        cls = f"oui-card oui-card-{variant}"
        if direction == "row":
            cls += " oui-stack-row"
            return Horizontal(*children, classes=cls)
        return Vertical(*children, classes=cls)

    if t in ("CardHeader", "Header"):
        title = to_js_string(p.get("title") or "")
        sub = to_js_string(p.get("subtitle") or "")
        txt = Text()
        if title:
            txt.append(title, style="bold #f8fafc")
        if sub:
            txt.append(f"\n{sub}" if title else sub, style="#94a3b8")
        return Static(txt, classes="oui-card-header")

    if t == "Separator":
        orient = "vertical" if p.get("orientation") == "vertical" else "horizontal"
        return Rule(orientation=orient, classes="oui-separator")

    # ── Typography & Callouts ────────────────────────────────────────────
    if t == "TextContent":
        text = to_js_string(p.get("text") or "")
        size = p.get("size") or "default"
        if any(tok in text for tok in ("**", "`", "\n- ", "# ")):
            return Static(RichMarkdown(text), classes=f"oui-text oui-text-{size}")
        style_map = {
            "small": "#94a3b8",
            "default": "#e2e8f0",
            "large": "bold #f8fafc",
            "small-heavy": "bold #cbd5e1",
            "large-heavy": "bold #fbbf24",
        }
        return Static(Text(text, style=style_map.get(size, "#e2e8f0")), classes=f"oui-text oui-text-{size}")

    if t == "MarkDownRenderer":
        md = to_js_string(p.get("textMarkdown") or "")
        variant = p.get("variant") or "clear"
        cls = f"oui-md oui-card-{variant}" if variant != "clear" else "oui-md"
        return Static(RichMarkdown(md), classes=cls)

    if t in ("Callout", "TextCallout"):
        vis = p.get("visible")
        if isinstance(vis, ReactiveBinding):
            if ctx.runtime.store.get(vis.target) is False:
                return None
        elif vis is False:
            return None
        variant = p.get("variant") or "info"
        title = to_js_string(p.get("title") or "")
        desc = to_js_string(p.get("description") or "")
        icon_map = {"info": "ℹ", "warning": "⚠", "error": "✖", "danger": "✖", "success": "✓", "neutral": "•"}
        col_map = {"info": "#38bdf8", "warning": "#facc15", "error": "#fb7185", "danger": "#fb7185", "success": "#34d399", "neutral": "#94a3b8"}
        c = col_map.get(variant, "#38bdf8")
        txt = Text()
        txt.append(f"{icon_map.get(variant, 'ℹ')} ", style=f"bold {c}")
        if title:
            txt.append(title, style=f"bold {c}")
        if desc:
            txt.append(f"\n{desc}" if title else desc, style="#e2e8f0")
        return Static(txt, classes=f"oui-callout oui-callout-{variant}")

    if t == "CodeBlock":
        lang = to_js_string(p.get("language") or "text")
        code = to_js_string(p.get("codeString") or "")
        return Static(Syntax(code, lang, theme="monokai", line_numbers=True, word_wrap=True), classes="oui-code")

    if t == "Metric":
        lbl = to_js_string(p.get("label") or "")
        val = to_js_string(p.get("value") if p.get("value") is not None else "—")
        delta = to_js_string(p.get("delta") or "")
        trend = p.get("trend") or "neutral"
        t_col = "#34d399" if trend == "up" else ("#fb7185" if trend == "down" else "#94a3b8")
        txt = Text()
        txt.append(f"{lbl}\n", style="#94a3b8")
        txt.append(val, style="bold #f8fafc")
        if delta:
            txt.append(f"  {delta}", style=f"bold {t_col}")
        return Static(txt, classes="oui-metric")

    if t == "TagBlock":
        tags = p.get("tags") or []
        txt = Text()
        for i, tg in enumerate(tags):
            if i > 0:
                txt.append(" ")
            txt.append(f" {to_js_string(tg)} ", style="bold #f8fafc on #1e293b")
        return Static(txt, classes="oui-tags")

    if t == "Tag":
        txt = Text(f" {to_js_string(p.get('text') or '')} ", style="bold #f8fafc on #334155")
        return Static(txt, classes="oui-tags")

    if t in ("Image", "ImageBlock"):
        alt = to_js_string(p.get("alt") or "Image")
        src = to_js_string(p.get("src") or "")
        txt = Text()
        txt.append("🖼  ", style="#38bdf8")
        txt.append(alt, style="bold #e2e8f0")
        if src:
            txt.append(f"\n{src}", style="#64748b")
        return Static(txt, classes="oui-callout oui-callout-neutral")

    if t == "ImageGallery":
        imgs = p.get("images") or []
        txt = Text("🖼  Gallery\n", style="bold #38bdf8")
        for im in imgs:
            if isinstance(im, dict):
                txt.append(f"• {im.get('alt') or im.get('src') or 'Image'}\n", style="#cbd5e1")
        return Static(txt, classes="oui-callout oui-callout-neutral")

    # ── Lists & FollowUps ────────────────────────────────────────────────
    if t == "ListBlock":
        items = p.get("items") or []
        variant = p.get("variant") or "bullet"
        widgets: list[Widget] = []
        for idx, it in enumerate(items):
            title = to_js_string(_el_prop(it, "title") or "")
            sub = to_js_string(_el_prop(it, "subtitle") or "")
            prefix = f"{idx + 1}." if variant == "number" else "•"
            act = _el_prop(it, "action")
            if isinstance(act, ActionPlan):
                btn = Button(f"{prefix} {title}", classes="oui-btn-tertiary")
                btn._oui_action = (title, form_name, act)  # type: ignore[attr-defined]
                widgets.append(btn)
            else:
                txt = Text()
                txt.append(f"{prefix} ", style="bold #f97316")
                txt.append(title, style="#f8fafc")
                if sub:
                    txt.append(f" — {sub}", style="#94a3b8")
                widgets.append(Static(txt, classes="oui-text"))
        return Vertical(*widgets, classes="oui-stack-col")

    if t == "FollowUpBlock":
        items = p.get("items") or []
        btns: list[Widget] = []
        for it in items:
            txt = to_js_string(_el_prop(it, "text") or "")
            if txt:
                b = Button(f"→ {txt}", classes="oui-btn-secondary")
                b._oui_action = (txt, form_name, None)  # type: ignore[attr-defined]
                btns.append(b)
        return Horizontal(*btns, classes="oui-stack-row")

    # ── Navigation: Tabs, Accordion, Steps, Carousel, Modal, SectionBlock ─
    if t == "Tabs":
        items = p.get("items") or []
        tabs: list[tuple[str, list[Widget]]] = []
        for idx, it in enumerate(items):
            trig = to_js_string(_el_prop(it, "trigger") or f"Tab {idx + 1}")
            content = _render_children(_el_prop(it, "content"), form_name, ctx)
            tabs.append((trig, content))
        return OpenUITabsWidget(tabs, stmt_key=node.statement_id or "tabs", active_tabs=ctx.active_tabs)

    if t in ("Accordion", "SectionBlock"):
        key = "items" if t == "Accordion" else "sections"
        items = p.get(key) or []
        widgets = []
        for it in items:
            trig = to_js_string(_el_prop(it, "trigger") or "Section")
            content = _render_children(_el_prop(it, "content"), form_name, ctx)
            widgets.append(Collapsible(*content, title=trig, collapsed=False, classes="oui-accordion"))
        return Vertical(*widgets, classes="oui-stack-col")

    if t == "Steps":
        items = p.get("items") or []
        txt = Text()
        for idx, it in enumerate(items):
            title = to_js_string(_el_prop(it, "title") or "")
            details = to_js_string(_el_prop(it, "details") or "")
            txt.append(f" {idx + 1} ", style="bold #0b0f17 on #f97316")
            txt.append(f" {title}\n", style="bold #f8fafc")
            if details:
                txt.append(f"   │ {details}\n", style="#94a3b8")
        return Static(txt, classes="oui-steps")

    if t == "Carousel":
        raw_slides = p.get("children") or []
        slides = [_render_children(s, form_name, ctx) for s in raw_slides]
        return CarouselWidget(slides, variant=p.get("variant") or "card")

    if t == "Modal":
        open_val = p.get("open")
        is_open = True
        close_target: str | None = None
        if isinstance(open_val, ReactiveBinding):
            close_target = open_val.target
            is_open = bool(ctx.runtime.store.get(close_target))
        elif open_val is False:
            is_open = False
        if not is_open:
            return None
        title = to_js_string(p.get("title") or "Dialog")
        children = _render_children(p.get("children"), form_name, ctx)
        header_row = [Static(Text(f"◆ {title}", style="bold #fbbf24"), classes="oui-card-header")]
        if close_target:
            close_btn = Button("✕ Close", classes="oui-btn-secondary")
            close_btn._oui_close_target = close_target  # type: ignore[attr-defined]
            header_row.append(close_btn)
        return Vertical(Horizontal(*header_row, classes="oui-stack-row"), *children, classes="oui-modal")

    # ── Table ────────────────────────────────────────────────────────────
    if t == "Table":
        cols = p.get("columns") or []
        if not cols:
            return Static(Text("Empty table", style="#64748b"), classes="oui-table")
        rt = RichTable(expand=True, border_style="#334155", header_style="bold #fbbf24", row_styles=["", "on #111827"])
        col_data: list[list[Any]] = []
        col_types: list[str] = []
        for c in cols:
            lbl = to_js_string(_el_prop(c, "label") or "")
            ctype = to_js_string(_el_prop(c, "type") or "string")
            data = _el_prop(c, "data")
            if not isinstance(data, list):
                data = []
            col_data.append(data)
            col_types.append(ctype)
            rt.add_column(lbl, justify="right" if ctype == "number" else "left", no_wrap=False)
        n_rows = max((len(d) for d in col_data), default=0)
        for r_idx in range(n_rows):
            row_cells: list[str] = []
            for c_idx, d in enumerate(col_data):
                val = d[r_idx] if r_idx < len(d) else ""
                if isinstance(val, ElementNode):
                    row_cells.append(to_js_string(val.props.get("label") or val.type_name))
                else:
                    row_cells.append(to_js_string(val))
            rt.add_row(*row_cells)
        return Static(rt, classes="oui-table")

    # ── Charts (all 9 OpenUI chart types) ────────────────────────────────
    if t == "BarChart":
        labels, series = p.get("labels") or [], p.get("series") or []
        var, xl, yl = p.get("variant") or "grouped", p.get("xLabel"), p.get("yLabel")
        return ResponsiveChart(lambda w: render_bar_chart(labels, series, variant=var, x_label=xl, y_label=yl, width=w))
    if t == "HorizontalBarChart":
        labels, series = p.get("labels") or [], p.get("series") or []
        var, xl, yl = p.get("variant") or "grouped", p.get("xLabel"), p.get("yLabel")
        return ResponsiveChart(lambda w: render_horizontal_bar_chart(labels, series, variant=var, x_label=xl, y_label=yl, width=w))
    if t == "LineChart":
        labels, series = p.get("labels") or [], p.get("series") or []
        var, xl, yl = p.get("variant") or "linear", p.get("xLabel"), p.get("yLabel")
        return ResponsiveChart(lambda w: render_line_or_area_chart(labels, series, area=False, variant=var, x_label=xl, y_label=yl, width=w))
    if t == "AreaChart":
        labels, series = p.get("labels") or [], p.get("series") or []
        var, xl, yl = p.get("variant") or "linear", p.get("xLabel"), p.get("yLabel")
        return ResponsiveChart(lambda w: render_line_or_area_chart(labels, series, area=True, variant=var, x_label=xl, y_label=yl, width=w))
    if t == "PieChart":
        labels, values = p.get("labels") or [], p.get("values") or []
        var, app_v = p.get("variant") or "pie", p.get("appearance") or "circular"
        return ResponsiveChart(lambda w: render_pie_or_radial_chart(labels, values, variant=var, appearance=app_v, radial=False, width=w))
    if t == "RadialChart":
        labels, values = p.get("labels") or [], p.get("values") or []
        return ResponsiveChart(lambda w: render_pie_or_radial_chart(labels, values, radial=True, width=w))
    if t == "SingleStackedBarChart":
        labels, values = p.get("labels") or [], p.get("values") or []
        return ResponsiveChart(lambda w: render_single_stacked_bar_chart(labels, values, width=w))
    if t == "RadarChart":
        labels, series = p.get("labels") or [], p.get("series") or []
        return ResponsiveChart(lambda w: render_radar_chart(labels, series, width=max(24, w - 2)))
    if t == "ScatterChart":
        ds, xl, yl = p.get("datasets") or [], p.get("xLabel"), p.get("yLabel")
        return ResponsiveChart(lambda w: render_scatter_chart(ds, x_label=xl, y_label=yl, width=w))

    # ── Forms & Interactive Controls ─────────────────────────────────────
    if t == "Form":
        fname = to_js_string(p.get("name") or "form")
        ctx.form_scopes[fname] = FormScope(name=fname)
        widgets = _render_children(p.get("fields"), fname, ctx)
        if p.get("buttons") is not None:
            widgets.extend(_render_children(p.get("buttons"), fname, ctx))
        return Vertical(*widgets, classes="oui-form")

    if t == "FormControl":
        lbl = to_js_string(p.get("label") or "")
        hint = to_js_string(p.get("hint") or "")
        inner = _render_children(p.get("input"), form_name, ctx)
        parts: list[Widget] = [Label(lbl, classes="oui-field-label")]
        parts.extend(inner)
        if hint:
            parts.append(Static(Text(hint, style="#64748b"), classes="oui-field-hint"))
        return Vertical(*parts, classes="oui-form-control")

    if t == "Label":
        return Label(to_js_string(p.get("text") or ""), classes="oui-field-label")

    if t == "Input":
        fname = to_js_string(p.get("name") or "input")
        ph = to_js_string(p.get("placeholder") or "")
        itype = to_js_string(p.get("type") or "text")
        rules = parse_structured_rules(p.get("rules"))
        cur, setter, _ = _resolve_field_binding(p.get("value"), form_name, fname, "input", ctx.runtime)
        field_key = f"{form_name or '__page__'}:{fname}"
        existing_err = ctx.field_errors.get(field_key, "")
        err_lbl = Static(Text(f"⚠ {existing_err}", style="#fb7185") if existing_err else "", classes="oui-field-error")
        inp = Input(
            value=to_js_string(cur) if cur is not None else "",
            placeholder=ph,
            password=(itype == "password"),
            classes="oui-input",
        )
        inp._oui_key = f"{node.statement_id or fname}:{fname}"  # type: ignore[attr-defined]

        def _validate_inp() -> str | None:
            msg = validate_field(inp.value, rules)
            if msg:
                ctx.field_errors[field_key] = msg
                err_lbl.update(Text(f"⚠ {msg}", style="#fb7185"))
            else:
                ctx.field_errors.pop(field_key, None)
                err_lbl.update("")
            return msg

        ctx.get_scope(form_name).validators.append(_validate_inp)
        inp._oui_setter = setter  # type: ignore[attr-defined]
        inp._oui_validator = _validate_inp  # type: ignore[attr-defined]
        return Vertical(inp, err_lbl, classes="oui-input-wrap")

    if t == "TextArea":
        fname = to_js_string(p.get("name") or "textarea")
        rules = parse_structured_rules(p.get("rules"))
        cur, setter, _ = _resolve_field_binding(p.get("value"), form_name, fname, "textarea", ctx.runtime)
        err_lbl = Static("", classes="oui-field-error")
        ta = TextArea(text=to_js_string(cur) if cur is not None else "", classes="oui-textarea")

        def _validate_ta() -> str | None:
            msg = validate_field(ta.text, rules)
            err_lbl.update(Text(f"⚠ {msg}", style="#fb7185") if msg else "")
            return msg

        ctx.get_scope(form_name).validators.append(_validate_ta)
        ta._oui_setter = setter  # type: ignore[attr-defined]
        ta._oui_validator = _validate_ta  # type: ignore[attr-defined]
        return Vertical(ta, err_lbl, classes="oui-input-wrap")

    if t == "Select":
        fname = to_js_string(p.get("name") or "select")
        items = p.get("items") or []
        opts = [(to_js_string(_el_prop(it, "label") or ""), to_js_string(_el_prop(it, "value") or "")) for it in items]
        cur, setter, _ = _resolve_field_binding(p.get("value"), form_name, fname, "select", ctx.runtime)
        val_arg = to_js_string(cur) if (cur is not None and any(v == to_js_string(cur) for _, v in opts)) else Select.NULL
        sel = Select(opts, value=val_arg, allow_blank=True, prompt=to_js_string(p.get("placeholder") or "Select..."), classes="oui-select")
        sel._oui_setter = setter  # type: ignore[attr-defined]
        return sel

    if t == "Slider":
        fname = to_js_string(p.get("name") or "slider")
        min_v = float(p.get("min") or 0)
        max_v = float(p.get("max") or 100)
        step = float(p.get("step") or 1)
        default_arr = p.get("defaultValue") or [min_v]
        cur, setter, _ = _resolve_field_binding(p.get("value"), form_name, fname, "slider", ctx.runtime)
        init_v = float(cur[0]) if isinstance(cur, list) and cur else float(default_arr[0])
        return SliderWidget(
            value=init_v,
            min_v=min_v,
            max_v=max_v,
            step=step,
            on_change=setter,
            label_text=to_js_string(p.get("label") or ""),
        )

    if t == "CheckBoxGroup":
        fname = to_js_string(p.get("name") or "checkboxes")
        items = p.get("items") or []
        cur, setter, _ = _resolve_field_binding(p.get("value"), form_name, fname, "checkbox", ctx.runtime)
        state_map = dict(cur) if isinstance(cur, dict) else {}
        cbs: list[Widget] = []
        for it in items:
            cname = to_js_string(_el_prop(it, "name") or "")
            clbl = to_js_string(_el_prop(it, "label") or cname)
            checked = bool(state_map.get(cname, _el_prop(it, "defaultChecked") or False))
            state_map[cname] = checked
            cb = Checkbox(clbl, value=checked, classes="oui-checkbox")
            cb._oui_group_update = (state_map, cname, setter)  # type: ignore[attr-defined]
            cbs.append(cb)
        return Vertical(*cbs, classes="oui-stack-col")

    if t == "SwitchGroup":
        fname = to_js_string(p.get("name") or "switches")
        items = p.get("items") or []
        cur, setter, _ = _resolve_field_binding(p.get("value"), form_name, fname, "switch", ctx.runtime)
        state_map = dict(cur) if isinstance(cur, dict) else {}
        rows: list[Widget] = []
        for it in items:
            sname = to_js_string(_el_prop(it, "name") or "")
            slbl = to_js_string(_el_prop(it, "label") or sname)
            checked = bool(state_map.get(sname, _el_prop(it, "defaultChecked") or False))
            state_map[sname] = checked
            sw = Switch(value=checked, classes="oui-switch")
            sw._oui_group_update = (state_map, sname, setter)  # type: ignore[attr-defined]
            rows.append(Horizontal(sw, Label(f" {slbl}", classes="oui-field-label"), classes="oui-stack-row"))
        return Vertical(*rows, classes="oui-stack-col")

    if t == "RadioGroup":
        fname = to_js_string(p.get("name") or "radio")
        items = p.get("items") or []
        cur, setter, _ = _resolve_field_binding(p.get("value"), form_name, fname, "radio", ctx.runtime)
        cur_str = to_js_string(cur if cur is not None else (p.get("defaultValue") or ""))
        rbtns = [
            RadioButton(to_js_string(_el_prop(it, "label") or ""), value=(to_js_string(_el_prop(it, "value") or "") == cur_str))
            for it in items
        ]
        vals = [to_js_string(_el_prop(it, "value") or "") for it in items]
        rs = RadioSet(*rbtns, classes="oui-radio")
        rs._oui_radio = (vals, setter)  # type: ignore[attr-defined]
        return rs

    if t == "DatePicker":
        fname = to_js_string(p.get("name") or "date")
        cur, setter, _ = _resolve_field_binding(p.get("value"), form_name, fname, "datepicker", ctx.runtime)
        inp = Input(value=to_js_string(cur) if cur is not None else "", placeholder="YYYY-MM-DD", classes="oui-input")
        inp._oui_setter = setter  # type: ignore[attr-defined]
        return inp

    if t == "Button":
        lbl = to_js_string(p.get("label") or "Button")
        variant = p.get("variant") or "primary"
        btype = p.get("type") or "normal"
        cls = "oui-btn-destructive" if btype == "destructive" else f"oui-btn-{variant}"
        btn = Button(lbl, classes=cls)
        act = p.get("action")
        btn._oui_action = (lbl, form_name, act if isinstance(act, ActionPlan) else None)  # type: ignore[attr-defined]
        return btn

    if t == "Buttons":
        direction = p.get("direction") or "row"
        btns = _render_children(p.get("buttons"), form_name, ctx)
        return Horizontal(*btns, classes="oui-stack-row") if direction == "row" else Vertical(*btns, classes="oui-stack-col")

    # Unknown component fallback diagnostic (§10)
    if ctx.debug_unknown:
        return Static(Text(f"⚠ Unknown component: {t}", style="#facc15"), classes="oui-callout oui-callout-warning")
    return None
