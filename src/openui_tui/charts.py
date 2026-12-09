"""True-color Unicode Braille & eighth-block terminal chart engine for OpenUI Lang."""

from __future__ import annotations

import math
from typing import Any

from rich.text import Text

PALETTE = [
    "#f97316",  # Ember orange
    "#38bdf8",  # Sky cyan
    "#34d399",  # Emerald
    "#a78bfa",  # Violet
    "#fb7185",  # Rose
    "#facc15",  # Gold
]

_EIGHTH_V = " ▁▂▃▄▅▆▇█"
_EIGHTH_H = " ▏▎▍▌▋▊▉█"

# Braille dot bit offsets for (dx in 0..1, dy in 0..3)
_BRAILLE_BITS = (
    (0x01, 0x02, 0x04, 0x40),
    (0x08, 0x10, 0x20, 0x80),
)


def _to_float(v: Any) -> float:
    if isinstance(v, bool) or v is None:
        return 0.0
    if isinstance(v, (int, float)):
        return 0.0 if math.isnan(v) or math.isinf(v) else float(v)
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def _fmt_num(v: float) -> str:
    if abs(v) >= 1_000_000:
        return f"{v / 1_000_000:.1f}M"
    if abs(v) >= 1_000:
        return f"{v / 1_000:.1f}k"
    if abs(v - round(v)) < 1e-6:
        return str(int(round(v)))
    return f"{v:.1f}"


def _extract_series(raw_series: list[Any]) -> list[tuple[str, list[float]]]:
    out: list[tuple[str, list[float]]] = []
    for idx, s in enumerate(raw_series or []):
        if hasattr(s, "props"):
            p = s.props
        elif isinstance(s, dict):
            p = s.get("props", s)
        else:
            continue
        cat = str(p.get("category") or p.get("name") or f"Series {idx + 1}")
        vals = [_to_float(x) for x in (p.get("values") or [])]
        out.append((cat, vals))
    return out


class BrailleCanvas:
    """2x4 sub-pixel Unicode Braille canvas with per-cell true-color RGB."""

    def __init__(self, width_cells: int, height_cells: int) -> None:
        self.w_cells = max(4, width_cells)
        self.h_cells = max(2, height_cells)
        self.pw = self.w_cells * 2
        self.ph = self.h_cells * 4
        self._bits: list[list[int]] = [[0] * self.w_cells for _ in range(self.h_cells)]
        self._colors: list[list[str | None]] = [[None] * self.w_cells for _ in range(self.h_cells)]

    def set_pixel(self, x: int, y: int, color: str | None = None, *, overwrite_color: bool = True) -> None:
        if x < 0 or y < 0 or x >= self.pw or y >= self.ph:
            return
        cx, dx = divmod(x, 2)
        cy, dy = divmod(y, 4)
        self._bits[cy][cx] |= _BRAILLE_BITS[dx][dy]
        if color is not None and (overwrite_color or self._colors[cy][cx] is None):
            self._colors[cy][cx] = color

    def draw_line(self, x0: int, y0: int, x1: int, y1: int, color: str | None = None) -> None:
        dx = abs(x1 - x0)
        dy = -abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx + dy
        x, y = x0, y0
        while True:
            self.set_pixel(x, y, color)
            if x == x1 and y == y1:
                break
            e2 = 2 * err
            if e2 >= dy:
                err += dy
                x += sx
            if e2 <= dx:
                err += dx
                y += sy

    def fill_below(self, x: int, y_top: int, y_bottom: int, color: str) -> None:
        for y in range(max(0, y_top), min(self.ph, y_bottom + 1)):
            if (x + y) % 2 == 0:
                self.set_pixel(x, y, color, overwrite_color=False)

    def to_rich_lines(self) -> list[Text]:
        lines: list[Text] = []
        for cy in range(self.h_cells):
            t = Text()
            for cx in range(self.w_cells):
                b = self._bits[cy][cx]
                ch = chr(0x2800 + b) if b else " "
                col = self._colors[cy][cx]
                if col and b:
                    t.append(ch, style=col)
                else:
                    t.append(ch)
            lines.append(t)
        return lines


def _legend(names: list[str]) -> Text:
    t = Text()
    for i, name in enumerate(names):
        if i > 0:
            t.append("   ")
        col = PALETTE[i % len(PALETTE)]
        t.append("● ", style=col)
        t.append(name, style="#cbd5e1")
    return t


def render_bar_chart(
    labels: list[Any],
    raw_series: list[Any],
    *,
    variant: str = "grouped",
    x_label: str | None = None,
    y_label: str | None = None,
    width: int = 38,
    height: int = 7,
) -> Text:
    str_labels = [str(x) for x in (labels or [])]
    series = _extract_series(raw_series)
    if not str_labels or not series:
        return Text("No chart data", style="#64748b italic")

    n_cats = len(str_labels)
    n_ser = len(series)
    stacked = variant == "stacked"

    if stacked:
        max_val = max(
            (sum(max(0.0, s[1][i]) if i < len(s[1]) else 0.0 for s in series) for i in range(n_cats)),
            default=1.0,
        )
    else:
        max_val = max((v for _, vals in series for v in vals), default=1.0)
    if max_val <= 0:
        max_val = 1.0

    out = Text()
    if y_label:
        out.append(f"{y_label}\n", style="bold #94a3b8")

    y_axis_w = 6
    plot_w = max(10, width - y_axis_w - 2)
    slot_w = max(2, plot_w // n_cats)
    bar_w = max(1, (slot_w - 1) if stacked else max(1, (slot_w - 1) // n_ser))

    for row in range(height, 0, -1):
        tick_val = max_val * (row / height)
        if row in (height, max(1, height // 2), 1):
            out.append(f"{_fmt_num(tick_val):>{y_axis_w - 1}} │", style="#475569")
        else:
            out.append(" " * (y_axis_w - 1) + "│", style="#334155")

        for ci in range(n_cats):
            if stacked:
                # Find dominant series at this row height
                cum = 0.0
                cell_ch = " "
                cell_col = PALETTE[0]
                row_low = (row - 1) / height * max_val
                row_high = row / height * max_val
                for si, (_, vals) in enumerate(series):
                    v = max(0.0, vals[ci]) if ci < len(vals) else 0.0
                    prev = cum
                    cum += v
                    if cum > row_low and prev < row_high:
                        frac = min(1.0, (cum - row_low) / (row_high - row_low))
                        eighths = max(1, min(8, round(frac * 8)))
                        cell_ch = _EIGHTH_V[eighths]
                        cell_col = PALETTE[si % len(PALETTE)]
                out.append(cell_ch * bar_w, style=cell_col)
                pad = max(1, slot_w - bar_w)
                out.append(" " * pad)
            else:
                used = 0
                for si, (_, vals) in enumerate(series):
                    v = max(0.0, vals[ci]) if ci < len(vals) else 0.0
                    h_eighths = round((v / max_val) * height * 8)
                    row_base = (row - 1) * 8
                    rem = max(0, min(8, h_eighths - row_base))
                    ch = _EIGHTH_V[rem]
                    out.append(ch * bar_w, style=PALETTE[si % len(PALETTE)])
                    used += bar_w
                pad = max(1, slot_w - used)
                out.append(" " * pad)
        out.append("\n")

    # X axis
    out.append(" " * (y_axis_w - 1) + "└" + "─" * (n_cats * slot_w) + "\n", style="#475569")
    lbl_line = " " * y_axis_w
    for lbl in str_labels:
        short = lbl[: max(1, slot_w - 1)]
        lbl_line += f"{short:<{slot_w}}"
    out.append(lbl_line.rstrip() + "\n", style="#94a3b8")
    if x_label:
        out.append(" " * y_axis_w + x_label + "\n", style="bold #94a3b8")
    out.append_text(_legend([s[0] for s in series]))
    return out


def render_horizontal_bar_chart(
    labels: list[Any],
    raw_series: list[Any],
    *,
    variant: str = "grouped",
    x_label: str | None = None,
    y_label: str | None = None,
    width: int = 38,
) -> Text:
    str_labels = [str(x) for x in (labels or [])]
    series = _extract_series(raw_series)
    if not str_labels or not series:
        return Text("No chart data", style="#64748b italic")

    lbl_w = min(12, max(len(l) for l in str_labels) + 1)
    bar_max_w = max(8, width - lbl_w - 9)
    stacked = variant == "stacked"
    if stacked:
        max_val = max(
            (sum(max(0.0, s[1][i]) if i < len(s[1]) else 0.0 for s in series) for i in range(len(str_labels))),
            default=1.0,
        )
    else:
        max_val = max((v for _, vals in series for v in vals), default=1.0)
    if max_val <= 0:
        max_val = 1.0

    out = Text()
    if y_label:
        out.append(f"{y_label}\n", style="bold #94a3b8")

    for ci, lbl in enumerate(str_labels):
        short = lbl[: lbl_w - 1]
        if stacked:
            out.append(f"{short:>{lbl_w - 1}} │", style="#cbd5e1")
            total = 0.0
            used_cells = 0
            for si, (_, vals) in enumerate(series):
                v = max(0.0, vals[ci]) if ci < len(vals) else 0.0
                total += v
                cells = max(1 if v > 0 else 0, round((v / max_val) * bar_max_w))
                out.append("█" * cells, style=PALETTE[si % len(PALETTE)])
                used_cells += cells
            out.append(f" {_fmt_num(total)}\n", style="#94a3b8")
        else:
            for si, (_, vals) in enumerate(series):
                v = max(0.0, vals[ci]) if ci < len(vals) else 0.0
                prefix = f"{short:>{lbl_w - 1}} │" if si == 0 else (" " * (lbl_w - 1) + " │")
                out.append(prefix, style="#cbd5e1" if si == 0 else "#334155")
                eighths = round((v / max_val) * bar_max_w * 8)
                full = eighths // 8
                rem = eighths % 8
                bar_str = "█" * full + (_EIGHTH_H[rem] if rem else "")
                out.append(bar_str or "▏", style=PALETTE[si % len(PALETTE)])
                out.append(f" {_fmt_num(v)}\n", style="#94a3b8")

    if x_label:
        out.append(" " * lbl_w + x_label + "\n", style="bold #94a3b8")
    out.append_text(_legend([s[0] for s in series]))
    return out


def render_line_or_area_chart(
    labels: list[Any],
    raw_series: list[Any],
    *,
    area: bool = False,
    variant: str = "linear",
    x_label: str | None = None,
    y_label: str | None = None,
    width: int = 38,
    height: int = 7,
) -> Text:
    str_labels = [str(x) for x in (labels or [])]
    series = _extract_series(raw_series)
    if not str_labels or not series:
        return Text("No chart data", style="#64748b italic")

    all_vals = [v for _, vals in series for v in vals]
    vmin = min(all_vals, default=0.0)
    vmax = max(all_vals, default=1.0)
    if area and vmin > 0:
        vmin = 0.0
    if math.isclose(vmin, vmax):
        vmax = vmin + 1.0

    y_axis_w = 6
    plot_w = max(10, width - y_axis_w - 2)
    canvas = BrailleCanvas(plot_w, height)

    for si, (_, vals) in enumerate(series):
        if not vals:
            continue
        col = PALETTE[si % len(PALETTE)]
        pts: list[tuple[int, int]] = []
        n_pts = len(vals)
        for i, v in enumerate(vals):
            px = round(i * (canvas.pw - 1) / max(1, n_pts - 1))
            norm = (v - vmin) / (vmax - vmin)
            py = round((1.0 - norm) * (canvas.ph - 1))
            pts.append((px, py))

        for i in range(len(pts) - 1):
            x0, y0 = pts[i]
            x1, y1 = pts[i + 1]
            if variant == "step":
                canvas.draw_line(x0, y0, x1, y0, col)
                canvas.draw_line(x1, y0, x1, y1, col)
            else:
                canvas.draw_line(x0, y0, x1, y1, col)

        if area:
            for x in range(canvas.pw):
                # Interpolate y at x
                t = x * max(1, len(pts) - 1) / max(1, canvas.pw - 1)
                idx = min(len(pts) - 2, int(t)) if len(pts) > 1 else 0
                if len(pts) == 1:
                    yt = pts[0][1]
                elif variant == "step":
                    yt = pts[idx][1]
                else:
                    frac = t - idx
                    yt = round(pts[idx][1] * (1 - frac) + pts[idx + 1][1] * frac)
                canvas.fill_below(x, yt + 1, canvas.ph - 1, col)

        for px, py in pts:
            canvas.set_pixel(px, py, col)

    out = Text()
    if y_label:
        out.append(f"{y_label}\n", style="bold #94a3b8")

    b_lines = canvas.to_rich_lines()
    for r, bl in enumerate(b_lines):
        if r == 0:
            out.append(f"{_fmt_num(vmax):>{y_axis_w - 1}} ┤", style="#475569")
        elif r == len(b_lines) // 2:
            mid = (vmin + vmax) / 2
            out.append(f"{_fmt_num(mid):>{y_axis_w - 1}} ┤", style="#475569")
        elif r == len(b_lines) - 1:
            out.append(f"{_fmt_num(vmin):>{y_axis_w - 1}} ┤", style="#475569")
        else:
            out.append(" " * (y_axis_w - 1) + "│", style="#334155")
        out.append_text(bl)
        out.append("\n")

    out.append(" " * (y_axis_w - 1) + "└" + "─" * plot_w + "\n", style="#475569")
    # X labels (show evenly spaced if many)
    step = max(1, len(str_labels) // 5)
    lbl_row = [" "] * plot_w
    last_end = -2
    for idx in range(0, len(str_labels), step):
        pos = round(idx * (plot_w - 1) / max(1, len(str_labels) - 1))
        s = str_labels[idx][:7]
        start = max(0, min(plot_w - len(s), pos - len(s) // 2))
        if start <= last_end:
            continue
        for k, ch in enumerate(s):
            lbl_row[start + k] = ch
        last_end = start + len(s)
    out.append(" " * y_axis_w + "".join(lbl_row).rstrip() + "\n", style="#94a3b8")
    if x_label:
        out.append(" " * y_axis_w + x_label + "\n", style="bold #94a3b8")
    out.append_text(_legend([s[0] for s in series]))
    return out


def render_pie_or_radial_chart(
    labels: list[Any],
    values: list[Any],
    *,
    variant: str = "pie",
    appearance: str = "circular",
    radial: bool = False,
    width: int = 38,
) -> Text:
    str_labels = [str(x) for x in (labels or [])]
    nums = [max(0.0, _to_float(x)) for x in (values or [])]
    n = min(len(str_labels), len(nums))
    if n == 0 or sum(nums[:n]) <= 0:
        return Text("No chart data", style="#64748b italic")

    str_labels = str_labels[:n]
    nums = nums[:n]
    total = sum(nums)

    cw = min(18, max(10, width // 2 - 2))
    ch = 7
    canvas = BrailleCanvas(cw, ch)
    cx, cy = canvas.pw / 2.0, canvas.ph / 2.0
    r_outer = min(cx, cy) - 1.5
    r_inner = r_outer * 0.48 if (variant == "donut" or radial) else 0.0

    if radial:
        max_v = max(nums) or 1.0
        for idx, v in enumerate(nums):
            ring_r = r_inner + (r_outer - r_inner) * ((idx + 1) / n)
            col = PALETTE[idx % len(PALETTE)]
            sweep = 2 * math.pi * (v / max_v)
            steps = 120
            for k in range(steps):
                ang = -math.pi / 2 + sweep * (k / steps)
                px = round(cx + ring_r * math.cos(ang))
                py = round(cy + ring_r * math.sin(ang))
                canvas.set_pixel(px, py, col)
    else:
        # Cumulative angles
        max_ang = math.pi if appearance == "semiCircular" else 2 * math.pi
        start_ang = math.pi if appearance == "semiCircular" else -math.pi / 2
        if appearance == "semiCircular":
            cy = canvas.ph - 2.0
            r_outer = min(cx, cy) - 1.0
            r_inner = r_outer * 0.45 if variant == "donut" else 0.0

        bounds: list[tuple[float, float, str]] = []
        cur_a = start_ang
        for idx, v in enumerate(nums):
            span = max_ang * (v / total)
            bounds.append((cur_a, cur_a + span, PALETTE[idx % len(PALETTE)]))
            cur_a += span

        for py in range(canvas.ph):
            for px in range(canvas.pw):
                dx, dy = px - cx, py - cy
                dist = math.hypot(dx, dy)
                if r_inner <= dist <= r_outer:
                    ang = math.atan2(dy, dx)
                    # Normalize angle relative to start_ang
                    rel = (ang - start_ang) % (2 * math.pi)
                    if rel <= max_ang + 1e-4:
                        acc = 0.0
                        for idx, v in enumerate(nums):
                            span = max_ang * (v / total)
                            if acc <= rel <= acc + span + 1e-4:
                                canvas.set_pixel(px, py, PALETTE[idx % len(PALETTE)])
                                break
                            acc += span

    b_lines = canvas.to_rich_lines()
    out = Text()
    for row_idx in range(max(len(b_lines), n)):
        if row_idx < len(b_lines):
            out.append_text(b_lines[row_idx])
        else:
            out.append(" " * cw)
        if row_idx < n:
            pct = (nums[row_idx] / total) * 100
            col = PALETTE[row_idx % len(PALETTE)]
            out.append("  ● ", style=col)
            out.append(f"{str_labels[row_idx]}: ", style="#e2e8f0")
            out.append(f"{_fmt_num(nums[row_idx])} ({pct:.1f}%)", style="#94a3b8")
        out.append("\n")
    return out


def render_single_stacked_bar_chart(labels: list[Any], values: list[Any], width: int = 38) -> Text:
    str_labels = [str(x) for x in (labels or [])]
    nums = [max(0.0, _to_float(x)) for x in (values or [])]
    n = min(len(str_labels), len(nums))
    if n == 0 or sum(nums[:n]) <= 0:
        return Text("No chart data", style="#64748b italic")
    total = sum(nums[:n])
    bar_w = max(10, width - 2)
    out = Text()
    for i in range(n):
        cells = max(1, round((nums[i] / total) * bar_w))
        out.append("█" * cells, style=PALETTE[i % len(PALETTE)])
    out.append("\n")
    for i in range(n):
        pct = (nums[i] / total) * 100
        out.append("● ", style=PALETTE[i % len(PALETTE)])
        out.append(f"{str_labels[i]} {pct:.0f}%  ", style="#cbd5e1")
    return out


def render_radar_chart(labels: list[Any], raw_series: list[Any], width: int = 44, height: int = 9) -> Text:
    str_labels = [str(x) for x in (labels or [])]
    series = _extract_series(raw_series)
    n_axes = len(str_labels)
    if n_axes < 3 or not series:
        return Text("Need ≥3 axes for RadarChart", style="#64748b italic")

    max_v = max((v for _, vals in series for v in vals), default=1.0) or 1.0
    canvas = BrailleCanvas(width, height)
    cx, cy = canvas.pw / 2.0, canvas.ph / 2.0
    rad = min(cx, cy) - 2.0

    # Draw axes
    for i in range(n_axes):
        ang = -math.pi / 2 + 2 * math.pi * (i / n_axes)
        canvas.draw_line(round(cx), round(cy), round(cx + rad * math.cos(ang)), round(cy + rad * math.sin(ang)), "#334155")

    for si, (_, vals) in enumerate(series):
        col = PALETTE[si % len(PALETTE)]
        pts: list[tuple[int, int]] = []
        for i in range(n_axes):
            v = max(0.0, vals[i]) if i < len(vals) else 0.0
            r = rad * (v / max_v)
            ang = -math.pi / 2 + 2 * math.pi * (i / n_axes)
            pts.append((round(cx + r * math.cos(ang)), round(cy + r * math.sin(ang))))
        for i in range(n_axes):
            x0, y0 = pts[i]
            x1, y1 = pts[(i + 1) % n_axes]
            canvas.draw_line(x0, y0, x1, y1, col)

    out = Text()
    for bl in canvas.to_rich_lines():
        out.append_text(bl)
        out.append("\n")
    out.append("Axes: " + " · ".join(str_labels) + "\n", style="#94a3b8")
    out.append_text(_legend([s[0] for s in series]))
    return out


def render_scatter_chart(
    raw_datasets: list[Any],
    *,
    x_label: str | None = None,
    y_label: str | None = None,
    width: int = 56,
    height: int = 8,
) -> Text:
    datasets: list[tuple[str, list[tuple[float, float]]]] = []
    for idx, ds in enumerate(raw_datasets or []):
        p = ds.props if hasattr(ds, "props") else (ds.get("props", ds) if isinstance(ds, dict) else {})
        name = str(p.get("name") or f"Set {idx + 1}")
        pts: list[tuple[float, float]] = []
        for pt in p.get("points") or []:
            pp = pt.props if hasattr(pt, "props") else (pt.get("props", pt) if isinstance(pt, dict) else {})
            pts.append((_to_float(pp.get("x")), _to_float(pp.get("y"))))
        if pts:
            datasets.append((name, pts))

    if not datasets:
        return Text("No scatter data", style="#64748b italic")

    xs = [x for _, pts in datasets for x, _ in pts]
    ys = [y for _, pts in datasets for _, y in pts]
    xmin, xmax = min(xs), max(xs)
    ymin, ymax = min(ys), max(ys)
    if math.isclose(xmin, xmax):
        xmax = xmin + 1.0
    if math.isclose(ymin, ymax):
        ymax = ymin + 1.0

    y_axis_w = 6
    plot_w = max(10, width - y_axis_w - 2)
    canvas = BrailleCanvas(plot_w, height)
    for si, (_, pts) in enumerate(datasets):
        col = PALETTE[si % len(PALETTE)]
        for x, y in pts:
            px = round((x - xmin) / (xmax - xmin) * (canvas.pw - 1))
            py = round((1.0 - (y - ymin) / (ymax - ymin)) * (canvas.ph - 1))
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    canvas.set_pixel(px + dx, py + dy, col)

    out = Text()
    if y_label:
        out.append(f"{y_label}\n", style="bold #94a3b8")
    b_lines = canvas.to_rich_lines()
    for r, bl in enumerate(b_lines):
        if r == 0:
            out.append(f"{_fmt_num(ymax):>{y_axis_w - 1}} ┤", style="#475569")
        elif r == len(b_lines) - 1:
            out.append(f"{_fmt_num(ymin):>{y_axis_w - 1}} ┤", style="#475569")
        else:
            out.append(" " * (y_axis_w - 1) + "│", style="#334155")
        out.append_text(bl)
        out.append("\n")
    out.append(" " * (y_axis_w - 1) + "└" + "─" * plot_w + "\n", style="#475569")
    if x_label:
        out.append(" " * y_axis_w + x_label + "\n", style="bold #94a3b8")
    out.append_text(_legend([d[0] for d in datasets]))
    return out
