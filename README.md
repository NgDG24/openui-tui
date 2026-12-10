# openui-tui

**Native Python OpenUI Lang 1.1 Parser, Reactive Runtime, and Streaming Terminal UI (TUI) Renderer.**

[![OpenUI Lang 1.1](https://img.shields.io/badge/OpenUI%20Lang-1.1-f97316?style=flat-square)](https://github.com/thesysdev/openui)
[![Official Conformance](https://img.shields.io/badge/OpenUI%201.0%20Conformance-71%2F71%20PASS-34d399?style=flat-square)](#conformance)
[![Components](https://img.shields.io/badge/Terminal%20Components-62%20Native-38bdf8?style=flat-square)](#component-coverage)
[![Tests](https://img.shields.io/badge/pytest-84%2F84%20passing-34d399?style=flat-square)](#conformance)
[![License: MIT](https://img.shields.io/badge/License-MIT-fbbf24?style=flat-square)](LICENSE)

> **Burn The Chat — Renderer Track (Firestarter)**: Bringing Generative UI out of the browser and natively into the terminal with zero UI dependencies in the core parser, true-color Unicode Braille charts, validated forms, reactive `$state`, live `Query`/`Mutation` lifecycles, and flicker-free token-by-token streaming.

---

## Why `openui-tui`?

The official OpenUI ecosystem (`thesysdev/openui`) supports React, Vue, Svelte, Angular, SwiftUI, Jetpack Compose, and chat channels — but had **no native Python OpenUI Lang parser** and **no Terminal/TUI renderer**.

`openui-tui` fills both gaps cleanly:
1. **`openui_lang`** — A pure-Python 3.11+ OpenUI Lang 1.1 parser, evaluator, incremental edit-mode merger, deterministic prompt generator, and reactive runtime with **zero external dependencies** (100% stdlib).
2. **`openui_tui`** — A true-color Textual + Rich TUI renderer supporting **62 OpenUI components** natively in the terminal, complete with 2×4 sub-pixel Unicode Braille (`⠀–⣿`) charts, eighth-block (`▁–█`) bar charts, validated interactive forms, and an interactive split-pane Studio CLI.

---

## Demo Video (58s)

Watch the full 58-second studio recording directly on GitHub: **[`demo/openui-tui-demo.mp4`](https://github.com/NgDG24/openui-tui/blob/main/demo/openui-tui-demo.mp4)** ([direct MP4](https://github.com/NgDG24/openui-tui/raw/main/demo/openui-tui-demo.mp4)).

[![openui-tui Demo Video](demo/screenshots/01_streaming_dashboard.png)](https://github.com/NgDG24/openui-tui/blob/main/demo/openui-tui-demo.mp4)

---

## Live Screenshots

| Streaming Incident Ops Dashboard | Validated Form & `@Run` Mutation |
| :---: | :---: |
| ![Streaming Dashboard](demo/screenshots/01_streaming_dashboard.png) | ![Interactive Form](demo/screenshots/02_interactive_form.png) |

| Edit-Mode Live Patching (`merge_statements`) | 100% Official Conformance Suite |
| :---: | :---: |
| ![Edit Patch](demo/screenshots/03_edit_patch.png) | ![Conformance Pass](demo/screenshots/06_conformance_pass.png) |

---

## 30-Second Quickstart

```bash
git clone https://github.com/NgDG24/openui-tui.git
cd openui-tui
python -m venv .venv
# Windows: .venv\Scripts\activate  |  macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"

# 1. Launch the 5-scene interactive TUI Studio (no API key required!)
openui-tui demo

# 2. Run the official OpenUI 1.0 conformance test suite right in your terminal
openui-tui conformance

# 3. Render any OpenUI Lang file or UNIX pipe
cat my_ui.oui | openui-tui render --stream
cat my_ui.oui | openui-tui render --static

# 4. Chat live with OpenAI / Anthropic / Ollama / OpenUI Gateway
OPENAI_API_KEY=sk-... openui-tui chat --provider openai --model gpt-4o-mini
```

### Studio Keybindings
- `1`–`5`: Switch between the 5 built-in interactive scenes (Ops Dashboard, Triage Form + Mutation, Edit-Mode Patch, Drop-and-Render Error Recovery, Live Local Telemetry)
- `R`: Replay token-by-token streaming from scratch
- `P`: Apply incremental edit-mode patch (`merge_statements`) in Scene 3
- `F1`: Toggle OpenUI Lang source split-pane
- `F2`: Toggle live `$state` / `Query` / `Mutation` / `Errors` Inspector
- `Q`: Quit

---

## Architecture

```text
  LLM Token Stream / .oui File / UNIX Pipe
                    │
                    ▼
┌───────────────────────────────────────────────────────────┐
│  openui_lang  (Pure Python 3.11+ Stdlib, Zero Deps)       │
│  ├─ message.py      (]]>openui: protocol & holdback)      │
│  ├─ preprocess.py   (fences, comments, trimming)          │
│  ├─ lexer.py        (ECMA-262 numbers, escapes, $/@)      │
│  ├─ statements.py   (multiline ternary & autoClose)       │
│  ├─ parser.py       (Batch + StreamingParser, schema)     │
│  ├─ evaluator.py    (14 built-ins, @Each, custom fns)     │
│  ├─ merge.py        (incremental edit-mode + reach GC)    │
│  ├─ serialize.py    (tree -> OpenUI Lang roundtrip)       │
│  ├─ prompt.py       (deterministic LibrarySpec prompts)   │
│  └─ runtime.py      (Query DAG, Mutation, Action runner)  │
└───────────────────────────────────────────────────────────┘
                    │
                    ▼
┌───────────────────────────────────────────────────────────┐
│  openui_tui  (Textual + Rich True-Color TUI Renderer)     │
│  ├─ library.py      (official openuiLibrary + extensions) │
│  ├─ charts.py       (BrailleCanvas + 9 chart types)       │
│  ├─ components.py   (62 native Textual widget builders)   │
│  ├─ renderer.py     (OpenUIRenderer drop-in widget)       │
│  ├─ llm.py          (OpenAI/Anthropic/Ollama/OpenUI SSE)  │
│  └─ app.py / cli.py (Studio App & `openui-tui` CLI)       │
└───────────────────────────────────────────────────────────┘
```

---

## Conformance

`openui_lang` is verified directly against the official `thesysdev/openui` `spec/fixtures/1.0/` conformance suite:

| Suite | Coverage | Result |
| --- | --- | --- |
| Parser / Lexer / Grammar / Streaming / Editing / Validation | **59 / 59** official fixtures | **100% PASS** |
| Headless Runtime Interactions (`$state`, `Query`, `Mutation`, `Form`) | **12 / 12** official fixtures | **100% PASS** |
| OpenUI 1.1 Extras (`@Each`, `]]>openui:`, `extend()`, prompt, cycles) | **5 / 5** tests | **100% PASS** |
| Terminal Charts & Textual Pilot Integration | **8 / 8** tests | **100% PASS** |
| **Total** | **84 / 84** tests | **ALL GREEN** |

---

## Component Coverage (62 Native Components)

- **Layout & Navigation**: `Stack`, `Card`, `CardHeader`, `Header`, `Separator`, `Tabs`, `TabItem`, `Accordion`, `AccordionItem`, `Steps`, `StepsItem`, `Carousel`, `Modal`, `SectionBlock`, `SectionItem`
- **Charts (Braille & Eighth-Block)**: `BarChart`, `HorizontalBarChart`, `LineChart`, `AreaChart`, `PieChart`, `RadialChart`, `SingleStackedBarChart`, `RadarChart`, `ScatterChart`, `Series`, `Slice`, `Point`, `ScatterSeries`
- **Forms & Controls**: `Form`, `FormControl`, `Label`, `Input`, `TextArea`, `Select`, `SelectItem`, `DatePicker`, `Slider`, `CheckBoxGroup`, `CheckBoxItem`, `RadioGroup`, `RadioItem`, `SwitchGroup`, `SwitchItem`, `Button`, `Buttons`
- **Data, Typography & Media**: `Table`, `Col`, `Metric`, `TextContent`, `MarkDownRenderer`, `Callout`, `TextCallout`, `CodeBlock`, `TagBlock`, `Tag`, `ListBlock`, `ListItem`, `FollowUpBlock`, `FollowUpItem`, `Image`, `ImageBlock`, `ImageGallery`

---

## Python API Usage

```python
from openui_lang import create_streaming_parser, generate_system_prompt
from openui_tui import OpenUIRenderer, tui_library

# 1. Generate deterministic OpenUI Lang system prompt for any LLM
system_prompt = generate_system_prompt(tui_library)

# 2. Stream-parse chunks in pure Python (no UI dependency)
parser = create_streaming_parser(tui_library)
result = parser.push('root = Stack([Metric("Users", 1240)])', is_complete=True)

# 3. Or embed OpenUIRenderer inside any Textual app
renderer = OpenUIRenderer(tool_provider={"listTickets": my_tool_fn})
renderer.push_chunk('root = Card([CardHeader("Live")])', is_complete=True)
```

---

## License

MIT License — see [LICENSE](LICENSE). Official OpenUI 1.0 conformance fixtures in `tests/fixtures/openui-1.0/` are from [`thesysdev/openui`](https://github.com/thesysdev/openui) (MIT).
