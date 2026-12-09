"""Reactive state store and form field state for OpenUI Lang 1.1 (§5.1, §5.3)."""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Callable


class StateStore:
    """Flat reactive map for `$variables` + scoped form/page fields."""

    def __init__(
        self,
        initial_state: dict[str, Any] | None = None,
        on_change: Callable[[], None] | None = None,
    ) -> None:
        self._state: dict[str, Any] = deepcopy(initial_state) if initial_state else {}
        self._defaults: dict[str, Any] = {}
        self._user_written: set[str] = set(self._state.keys())
        self._fields: dict[str, dict[str, dict[str, Any]]] = {}  # scope -> field -> {value, componentType}
        self._on_change = on_change

    def set_on_change(self, cb: Callable[[], None] | None) -> None:
        self._on_change = cb

    def _notify(self) -> None:
        if self._on_change is not None:
            self._on_change()

    def apply_declarations(self, declarations: dict[str, Any]) -> None:
        """Apply parsed `$var` defaults without overwriting user-written values (§5.1)."""
        for name, default_val in declarations.items():
            self._defaults[name] = deepcopy(default_val)
            if name not in self._user_written:
                self._state[name] = deepcopy(default_val)

    def get(self, name: str) -> Any:
        return self._state.get(name, None)

    def set(self, name: str, value: Any, *, notify: bool = True) -> None:
        changed = (name not in self._state) or (self._state[name] != value)
        self._state[name] = value
        self._user_written.add(name)
        if notify and changed:
            self._notify()

    def reset(self, names: list[str], *, notify: bool = True) -> None:
        for name in names:
            self._user_written.discard(name)
            self._state[name] = deepcopy(self._defaults.get(name, None))
        if notify:
            self._notify()

    def snapshot(self) -> dict[str, Any]:
        return deepcopy(self._state)

    def set_field(
        self,
        form_name: str | None,
        component_type: str | None,
        field_name: str,
        value: Any,
        *,
        notify: bool = False,
    ) -> None:
        scope = form_name or "__page__"
        bucket = self._fields.setdefault(scope, {})
        existing = bucket.get(field_name, {})
        ctype = component_type or existing.get("componentType") or "input"
        bucket[field_name] = {"value": value, "componentType": ctype}
        if notify:
            self._notify()

    def get_field(self, form_name: str | None, field_name: str) -> Any:
        scope = form_name or "__page__"
        entry = self._fields.get(scope, {}).get(field_name)
        return entry["value"] if entry is not None else None

    def get_form_state(self, form_name: str | None) -> dict[str, Any] | None:
        """Build `formState` payload per spec/language.md §6.3."""
        if form_name:
            fields = self._fields.get(form_name)
            if not fields:
                return None
            return {form_name: deepcopy(fields)}
        # Page-level state: $variables with plain values + page-level fields
        out: dict[str, Any] = {}
        for k, v in self._state.items():
            out[k] = deepcopy(v)
        page_fields = self._fields.get("__page__", {})
        for fname, fval in page_fields.items():
            out[fname] = deepcopy(fval)
        return out or None


def create_store(
    initial_state: dict[str, Any] | None = None,
    on_change: Callable[[], None] | None = None,
) -> StateStore:
    return StateStore(initial_state=initial_state, on_change=on_change)
