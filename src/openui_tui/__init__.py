"""openui_tui — Native true-color streaming Terminal UI (TUI) renderer for OpenUI Lang 1.1."""

from .library import load_tui_library, tui_library
from .renderer import OpenUIRenderer

__all__ = ["OpenUIRenderer", "load_tui_library", "tui_library"]
