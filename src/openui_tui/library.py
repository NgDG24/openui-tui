"""Official OpenUI LibrarySpec loader + extended TUI component library."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from openui_lang import Library, define_component

_SPECS_DIR = Path(__file__).resolve().parent / "specs"


def load_tui_library(spec_path: Path | str | None = None) -> Library:
    """Load the official openuiLibrary spec and extend with Metric/Header/List/FollowUp/Section."""
    path = Path(spec_path) if spec_path else (_SPECS_DIR / "playground-system-prompt.spec.json")
    spec: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    base = Library.from_spec(spec)

    if spec_path is not None:
        return base

    extra_components = []
    if "Metric" not in base.components:
        extra_components.append(
            {
                "component": define_component(
                    name="Metric",
                    description="KPI metric tile with label, value, and optional delta",
                    props={
                        "type": "object",
                        "properties": {
                            "label": {"type": "string"},
                            "value": {"type": ["string", "number"]},
                            "delta": {"type": "string"},
                            "trend": {"type": "string", "enum": ["up", "down", "neutral"]},
                        },
                        "required": ["label", "value"],
                    },
                ),
                "slots": ["Stack.children", "Card.children"],
            }
        )
    if "Header" not in base.components:
        extra_components.append(
            {
                "component": define_component(
                    name="Header",
                    description="Section or page header with title and optional subtitle",
                    props={
                        "type": "object",
                        "properties": {
                            "title": {"type": "string"},
                            "subtitle": {"type": "string"},
                        },
                        "required": ["title"],
                    },
                ),
                "slots": ["Stack.children", "Card.children"],
            }
        )
    if "ListItem" not in base.components:
        extra_components.append(
            {
                "component": define_component(
                    name="ListItem",
                    description="Single item in a ListBlock",
                    props={
                        "type": "object",
                        "properties": {
                            "title": {"type": "string"},
                            "subtitle": {"type": "string"},
                            "action": {"$ref": "#/$defs/ActionExpression"},
                        },
                        "required": ["title"],
                    },
                ),
                "slots": [],
            }
        )
    if "ListBlock" not in base.components:
        extra_components.append(
            {
                "component": define_component(
                    name="ListBlock",
                    description="Vertical list of ListItem rows",
                    props={
                        "type": "object",
                        "properties": {
                            "items": {"type": "array", "items": {"$ref": "#/$defs/ListItem"}},
                            "variant": {"type": "string", "enum": ["number", "bullet"]},
                        },
                        "required": ["items"],
                    },
                ),
                "slots": ["Stack.children", "Card.children"],
            }
        )
    if "FollowUpItem" not in base.components:
        extra_components.append(
            {
                "component": define_component(
                    name="FollowUpItem",
                    description="Clickable follow-up suggestion prompt",
                    props={
                        "type": "object",
                        "properties": {
                            "text": {"type": "string"},
                        },
                        "required": ["text"],
                    },
                ),
                "slots": [],
            }
        )
    if "FollowUpBlock" not in base.components:
        extra_components.append(
            {
                "component": define_component(
                    name="FollowUpBlock",
                    description="Clickable follow-up chips",
                    props={
                        "type": "object",
                        "properties": {
                            "items": {"type": "array", "items": {"$ref": "#/$defs/FollowUpItem"}},
                        },
                        "required": ["items"],
                    },
                ),
                "slots": ["Stack.children", "Card.children"],
            }
        )
    if "SectionItem" not in base.components:
        extra_components.append(
            {
                "component": define_component(
                    name="SectionItem",
                    description="Collapsible section entry",
                    props={
                        "type": "object",
                        "properties": {
                            "value": {"type": "string"},
                            "trigger": {"type": "string"},
                            "content": {"type": "array", "items": {"type": "object"}},
                        },
                        "required": ["value", "trigger", "content"],
                    },
                ),
                "slots": [],
            }
        )
    if "SectionBlock" not in base.components:
        extra_components.append(
            {
                "component": define_component(
                    name="SectionBlock",
                    description="Group of collapsible sections",
                    props={
                        "type": "object",
                        "properties": {
                            "sections": {"type": "array", "items": {"$ref": "#/$defs/SectionItem"}},
                            "isFoldable": {"type": "boolean"},
                        },
                        "required": ["sections"],
                    },
                ),
                "slots": ["Stack.children", "Card.children"],
            }
        )

    return base.extend(components={"add": extra_components})


tui_library = load_tui_library()
