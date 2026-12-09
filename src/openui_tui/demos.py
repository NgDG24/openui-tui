"""5 zero-API-key interactive OpenUI Lang 1.1 demo scenes + live local Python tools."""

from __future__ import annotations

import asyncio
import os
import platform
import shutil
import time
from dataclasses import dataclass
from typing import Any, Callable


@dataclass
class DemoScene:
    id: int
    key: str
    title: str
    subtitle: str
    program: str
    patch: str | None = None
    tools_factory: Callable[[], dict[str, Any]] | None = None


# ─── Scene 1: Incident Ops Dashboard ─────────────────────────────────────────

SCENE_1_PROGRAM = """$region = "ALL"
root = Stack([hero, filters, kpis, charts_tab], "column", "m")
hero = Card([CardHeader("Incident Ops Command Center", "Live OpenUI Lang 1.1 streaming dashboard with @Filter, @Count, @Sum, @Avg & Braille charts")], "sunk")
filters = Buttons([btn_all, btn_us, btn_eu, btn_apac], "row")
btn_all = Button("ALL Regions", @Set($region, "ALL"), $region == "ALL" ? "primary" : "secondary")
btn_us = Button("US-EAST", @Set($region, "US-EAST"), $region == "US-EAST" ? "primary" : "secondary")
btn_eu = Button("EU-WEST", @Set($region, "EU-WEST"), $region == "EU-WEST" ? "primary" : "secondary")
btn_apac = Button("APAC", @Set($region, "APAC"), $region == "APAC" ? "primary" : "secondary")
kpis = Stack([kpi_open, kpi_p1, kpi_mttr, kpi_sla], "row", "s")
kpi_open = Metric("Active Incidents", @Count(incidents.rows), "+2 live", "neutral")
kpi_p1 = Metric("Critical (P1)", @Count(@Filter(incidents.rows, "severity", "==", "P1")), "needs triage", "down")
kpi_mttr = Metric("Avg MTTR (min)", @Round(@Avg(incidents.rows.mttr), 1), "-14% vs wk", "up")
kpi_sla = Metric("Impacted Users", @Sum(incidents.rows.users), "real-time", "neutral")
charts_tab = Tabs([tab_charts, tab_table, tab_breakdown])
tab_charts = TabItem("charts", "Charts & Trends", [charts_row])
tab_table = TabItem("table", "Incident Queue", [inc_table])
tab_breakdown = TabItem("donut", "Severity Mix", [donut_card])
charts_row = Stack([bar_card, line_card], "row", "m")
bar_card = Card([CardHeader("Events by Service"), BarChart(incidents.services, [Series("Errors", incidents.errors), Series("Warnings", incidents.warnings)], "grouped")], "card")
line_card = Card([CardHeader("Latency p99 (ms)"), LineChart(incidents.hours, [Series("API", incidents.p99), Series("DB", incidents.db_p99)], "linear")], "card")
donut_card = Card([CardHeader("Incident Severity Distribution"), PieChart(["P1 Critical", "P2 High", "P3 Normal"], incidents.sev_counts, "donut")], "card")
inc_table = Card([Table([Col("ID", incidents.rows.id), Col("Service", incidents.rows.service), Col("Region", incidents.rows.region), Col("Severity", incidents.rows.severity), Col("MTTR (m)", incidents.rows.mttr, "number"), Col("Users", incidents.rows.users, "number")])], "card")
incidents = Query("listIncidents", {region: $region}, {rows: [], services: ["Auth", "Pay", "Edge"], errors: [0, 0, 0], warnings: [0, 0, 0], hours: ["00h", "06h", "12h", "18h"], p99: [0, 0, 0, 0], db_p99: [0, 0, 0, 0], sev_counts: [1, 1, 1]})"""


def _make_scene1_tools() -> dict[str, Any]:
    all_rows = [
        {"id": "INC-901", "service": "Auth-Gateway", "region": "US-EAST", "severity": "P1", "mttr": 18, "users": 4200},
        {"id": "INC-902", "service": "Checkout-API", "region": "EU-WEST", "severity": "P1", "mttr": 24, "users": 3100},
        {"id": "INC-903", "service": "Edge-CDN", "region": "APAC", "severity": "P2", "mttr": 11, "users": 890},
        {"id": "INC-904", "service": "Billing-Worker", "region": "US-EAST", "severity": "P2", "mttr": 15, "users": 640},
        {"id": "INC-905", "service": "Search-Index", "region": "EU-WEST", "severity": "P3", "mttr": 7, "users": 210},
        {"id": "INC-906", "service": "Notify-Push", "region": "APAC", "severity": "P3", "mttr": 9, "users": 150},
    ]

    async def list_incidents(args: dict[str, Any]) -> dict[str, Any]:
        reg = args.get("region") or "ALL"
        rows = all_rows if reg == "ALL" else [r for r in all_rows if r["region"] == reg]
        if reg == "US-EAST":
            p99 = [142, 168, 295, 240, 198, 175]
            db_p99 = [48, 55, 112, 92, 74, 65]
            errs = [34, 18, 9, 12]
            warns = [52, 41, 22, 19]
        elif reg == "EU-WEST":
            p99 = [118, 134, 210, 260, 184, 152]
            db_p99 = [39, 44, 88, 105, 68, 52]
            errs = [12, 42, 15, 8]
            warns = [28, 63, 30, 14]
        elif reg == "APAC":
            p99 = [95, 102, 148, 132, 115, 108]
            db_p99 = [31, 35, 52, 46, 40, 36]
            errs = [8, 11, 24, 14]
            warns = [19, 25, 44, 21]
        else:
            p99 = [120, 145, 228, 254, 196, 162]
            db_p99 = [42, 50, 95, 102, 71, 58]
            errs = [46, 60, 33, 20]
            warns = [80, 104, 66, 33]

        p1 = sum(1 for r in rows if r["severity"] == "P1")
        p2 = sum(1 for r in rows if r["severity"] == "P2")
        p3 = sum(1 for r in rows if r["severity"] == "P3")
        return {
            "rows": rows,
            "services": ["Auth", "Pay", "Edge", "Search"],
            "errors": errs,
            "warnings": warns,
            "hours": ["00h", "04h", "08h", "12h", "16h", "20h"],
            "p99": p99,
            "db_p99": db_p99,
            "sev_counts": [max(1, p1), max(1, p2), max(1, p3)],
        }

    return {"listIncidents": list_incidents}


# ─── Scene 2: Ticket Triage & Mutation Studio ────────────────────────────────

SCENE_2_PROGRAM = """$email = "alex@acme.dev"
$title = ""
$sev = "P2"
$sla = [4]
$channels = {slack: true, pager: false}
root = Stack([banner, main_row], "column", "m")
banner = Card([CardHeader("Ticket Triage & Mutation Studio", "Validated Form + two-way $binding + @Run(createTicket) Mutation lifecycle")], "sunk")
main_row = Stack([form_card, queue_card], "row", "m")
form_card = Card([triage_form, mut_status], "card")
triage_form = Form("triage", Buttons([submit_btn, reset_btn], "row"), [f_email, f_title, f_sev, f_sla, f_notify])
f_email = FormControl("Reporter Email", Input("email", "ops@company.com", "email", {required: true, email: true}, $email), "Validated via RFC email rule")
f_title = FormControl("Incident Summary", Input("title", "e.g. Redis cluster OOM in us-east", "text", {required: true, minLength: 4}, $title))
f_sev = FormControl("Severity", Select("severity", [SelectItem("P1", "P1 — Critical"), SelectItem("P2", "P2 — High"), SelectItem("P3", "P3 — Normal")], "Pick severity", null, $sev))
f_sla = FormControl("Target SLA (hours)", Slider("sla", "discrete", 1, 24, 1, [4], "Hours", null, $sla))
f_notify = FormControl("Alert Channels", CheckBoxGroup("channels", [CheckBoxItem("Slack #ops-fire", "Post alert", "slack", true), CheckBoxItem("PagerDuty", "Page on-call", "pager", false)], null, $channels))
submit_btn = Button("Create Ticket", Action([@Run(createMut), @Run(ticketsQuery), @ToAssistant("Ticket created", {email: $email, severity: $sev})]), "primary")
reset_btn = Button("Reset Form", @Reset($title, $sev, $sla), "secondary")
mut_status = createMut.status == "loading" ? Callout("info", "Submitting Mutation...", "Calling createTicket tool asynchronously") : (createMut.status == "success" ? Callout("success", "Ticket Created", "Mutation succeeded and refreshed queue") : TextContent("Ready to submit", "small"))
queue_card = Card([CardHeader("Live Ticket Queue"), Table([Col("ID", ticketsQuery.rows.id), Col("Summary", ticketsQuery.rows.title), Col("Sev", ticketsQuery.rows.sev), Col("SLA", ticketsQuery.rows.sla, "number")])], "card")
ticketsQuery = Query("listTickets", {}, {rows: []})
createMut = Mutation("createTicket", {email: $email, title: $title, severity: $sev, sla: $sla, channels: $channels})"""


def _make_scene2_tools() -> dict[str, Any]:
    tickets = [
        {"id": "TCK-101", "title": "Auth token latency spike", "sev": "P1", "sla": 2},
        {"id": "TCK-102", "title": "Webhook retry queue backlog", "sev": "P2", "sla": 6},
    ]
    counter = [103]

    async def list_tickets(args: dict[str, Any]) -> dict[str, Any]:
        return {"rows": list(tickets)}

    async def create_ticket(args: dict[str, Any]) -> dict[str, Any]:
        await asyncio.sleep(0.25)
        sla_v = args.get("sla")
        sla_num = sla_v[0] if isinstance(sla_v, list) and sla_v else 4
        new_t = {
            "id": f"TCK-{counter[0]}",
            "title": args.get("title") or "Untitled incident",
            "sev": args.get("severity") or "P2",
            "sla": sla_num,
        }
        counter[0] += 1
        tickets.insert(0, new_t)
        return {"created": new_t}

    return {"listTickets": list_tickets, "createTicket": create_ticket}


# ─── Scene 3: Edit-Mode Live Patching ────────────────────────────────────────

SCENE_3_PROGRAM = """$note = "Keep investigating EU-WEST latency"
root = Stack([hdr, alert, note_card, chart_card], "column", "m")
hdr = Card([CardHeader("Edit-Mode Live Patching", "Press [P] to merge an incremental OpenUI Lang patch while preserving your $note")], "sunk")
alert = Callout("warning", "Temporary Banner", "This banner will be deleted by `alert = null` in the patch!")
note_card = Card([FormControl("Operator Note (preserved across patch)", Input("note", "Type any note...", "text", null, $note))], "card")
chart_card = Card([CardHeader("Throughput (req/s) — BarChart v1"), BarChart(["10:00", "10:05", "10:10", "10:15", "10:20"], [Series("Requests", [420, 580, 610, 540, 720])])], "card")"""

SCENE_3_PATCH = """```openui-lang
alert = null
root = Stack([hdr, note_card, chart_card], "column", "m")
chart_card = Card([CardHeader("Throughput (req/s) — Upgraded AreaChart v2"), AreaChart(["10:00", "10:05", "10:10", "10:15", "10:20"], [Series("Requests", [420, 580, 610, 540, 720]), Series("Baseline", [380, 410, 450, 460, 490])], "linear")], "card")
```"""


# ─── Scene 4: Drop-and-Render Error Recovery ─────────────────────────────────

SCENE_4_PROGRAM = """$healthy = true
root = Stack([hdr, status_msg, broken_unknown, broken_enum, broken_missing, valid_card], "column", "m")
hdr = Card([CardHeader("Drop-and-Render Error Recovery", "Invalid components & props degrade cleanly — the rest of the UI keeps rendering")], "sunk")
status_msg = $healthy
  ? Callout("success", "Runtime Isolation Active", "Multi-line ternary + broken LLM fragments never crash the host")
  : Callout("error", "Degraded", "Check inspector")
broken_unknown = HoloDeck("enterprise-grid", 42)
broken_enum = Callout("purple", "Bad Enum", "Invalid variant is dropped")
broken_missing = BarChart(["Jan", "Feb"])
valid_card = Card([CardHeader("Healthy Telemetry"), Metric("Parser Resilience", "100%", "3 errors isolated", "up"), Table([Col("Check", ["Unknown Comp", "Bad Enum", "Missing Prop"]), Col("Recovery", ["Dropped", "Dropped", "Dropped"]), Col("Host Crash", ["No", "No", "No"])])], "card")"""


# ─── Scene 5: Live Local Machine Telemetry ───────────────────────────────────

SCENE_5_PROGRAM = """root = Stack([hdr, kpis, charts_row, storage_card], "column", "m")
hdr = Card([CardHeader("Live Local Machine Telemetry", "Real Python Query('getSystemStats') polling every 2s with rolling Braille sparkline")], "sunk")
kpis = Stack([m_os, m_py, m_cpu, m_disk], "row", "s")
m_os = Metric("Host OS", stats.os, stats.arch, "neutral")
m_py = Metric("Python Runtime", stats.python, "native", "up")
m_cpu = Metric("CPU Cores", stats.cpus, "online", "up")
m_disk = Metric("Disk Free (GB)", stats.disk_free_gb, stats.disk_pct, "neutral")
charts_row = Stack([spark_card, hbar_card], "row", "m")
spark_card = Card([CardHeader("Live Process Load Sparkline"), LineChart(stats.ticks, [Series("Load %", stats.history)], "linear")], "card")
hbar_card = Card([CardHeader("Storage Breakdown (GB)"), HorizontalBarChart(["Used", "Free"], [Series("Disk", [stats.disk_used_gb, stats.disk_free_gb])])], "card")
storage_card = Card([CardHeader("Disk Allocation"), SingleStackedBarChart(["Used", "Free"], [stats.disk_used_gb, stats.disk_free_gb])], "card")
stats = Query("getSystemStats", {}, {os: "Windows", arch: "x64", python: "3.13", cpus: 8, disk_free_gb: 100, disk_used_gb: 100, disk_pct: "50%", ticks: ["t0"], history: [20]}, 2)"""


def _make_scene5_tools() -> dict[str, Any]:
    history: list[float] = [18.0, 24.0, 21.0, 32.0, 28.0, 35.0, 29.0]
    ticks: list[str] = ["t-6", "t-5", "t-4", "t-3", "t-2", "t-1", "now"]
    step = [0]

    async def get_system_stats(args: dict[str, Any]) -> dict[str, Any]:
        usage = shutil.disk_usage(os.getcwd())
        used_gb = round(usage.used / (1024**3), 1)
        free_gb = round(usage.free / (1024**3), 1)
        total_gb = max(1.0, used_gb + free_gb)
        pct = f"{round((free_gb / total_gb) * 100)}% free"
        # Deterministic + live jitter from process cpu time
        step[0] += 1
        cpu_sample = round(18.0 + ((time.process_time() * 100 + step[0] * 7) % 38), 1)
        history.append(cpu_sample)
        if len(history) > 14:
            history.pop(0)
        t_labels = [f"t-{len(history) - 1 - i}" if i < len(history) - 1 else "now" for i in range(len(history))]
        return {
            "os": platform.system(),
            "arch": platform.machine() or "x86_64",
            "python": platform.python_version(),
            "cpus": os.cpu_count() or 4,
            "disk_free_gb": free_gb,
            "disk_used_gb": used_gb,
            "disk_pct": pct,
            "ticks": t_labels,
            "history": list(history),
        }

    return {"getSystemStats": get_system_stats}


DEMO_SCENES: list[DemoScene] = [
    DemoScene(
        id=1,
        key="ops",
        title="1:Ops",
        subtitle="Streaming Dashboard + Reactive Filters",
        program=SCENE_1_PROGRAM,
        tools_factory=_make_scene1_tools,
    ),
    DemoScene(
        id=2,
        key="triage",
        title="2:Form",
        subtitle="Validated Form + @Run Mutation",
        program=SCENE_2_PROGRAM,
        tools_factory=_make_scene2_tools,
    ),
    DemoScene(
        id=3,
        key="edit",
        title="3:Patch",
        subtitle="Live merge_statements() + $state Preservation",
        program=SCENE_3_PROGRAM,
        patch=SCENE_3_PATCH,
    ),
    DemoScene(
        id=4,
        key="errors",
        title="4:Errors",
        subtitle="Drop-and-Render + Structured Diagnostics",
        program=SCENE_4_PROGRAM,
    ),
    DemoScene(
        id=5,
        key="telemetry",
        title="5:Stats",
        subtitle="Live Python Query + 2s Refresh Sparkline",
        program=SCENE_5_PROGRAM,
        tools_factory=_make_scene5_tools,
    ),
]
