"""Official OpenUI 1.0 conformance test suite (parser, streaming, editing, validation)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from openui_lang import (
    ActionPlan,
    ActionStep,
    ElementNode,
    EvaluationContext,
    Library,
    OpenUIError,
    ParseResult,
    ReactiveBinding,
    create_parser,
    create_streaming_parser,
    evaluate,
    evaluate_root,
    json_to_openui,
    merge_statements,
    parse_structured_rules,
    validate_field,
)
from openui_lang.lexer import tokenize
from openui_lang.statements import split_statements

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures" / "openui-1.0"
SPEC = json.loads((FIXTURES_DIR / "library.json").read_text(encoding="utf-8"))

FUNCTIONS_IMPL = {
    "Upper": lambda args: str(args.get("text") if args.get("text") is not None else "").upper(),
}

LIBRARY = Library.from_spec(SPEC, functions_impl=FUNCTIONS_IMPL)
ACTION_PARAMS = {
    name: list((adef.get("params") or {}).get("properties", {}).keys())
    for name, adef in (SPEC.get("schema", {}).get("actions") or {}).items()
}


def _summarize_action(step: ActionStep, ev_fn: Any) -> dict[str, Any]:
    if step.type == "continue_conversation":
        args = [step.message] if step.context is None else [step.message, step.context]
        return {"action": "ToAssistant", "args": args}
    if step.type == "open_url":
        return {"action": "OpenUrl", "args": [step.url]}
    if step.type == "set":
        val = ev_fn(step.value_ast) if step.value_ast is not None else None
        return {"action": "Set", "args": [step.target, val]}
    if step.type == "reset":
        return {"action": "Reset", "args": list(step.targets)}
    if step.type == "run":
        return {"action": "Run", "args": [step.statement_id]}
    keys = ACTION_PARAMS.get(step.name, list(step.params.keys()))
    return {"action": step.name, "args": [_summarize(step.params.get(k), ev_fn) for k in keys]}


def _summarize(v: Any, ev_fn: Any) -> Any:
    if v is None or not isinstance(v, (dict, list, ElementNode, ActionPlan, ReactiveBinding)):
        return v
    if isinstance(v, list):
        return [_summarize(x, ev_fn) for x in v]
    if isinstance(v, ElementNode):
        props = {}
        for k, pv in v.props.items():
            s = _summarize(pv, ev_fn)
            if s is not None:
                props[k] = s
        return {"type": v.type_name, "props": props}
    if isinstance(v, ActionPlan):
        return {"actions": [_summarize_action(s, ev_fn) for s in v.steps]}
    if isinstance(v, ReactiveBinding):
        return {"$binding": v.target}
    return {k: _summarize(pv, ev_fn) for k, pv in v.items()}


def _evaluate_result(result: ParseResult) -> dict[str, Any]:
    runtime_errors: list[OpenUIError] = []
    state = dict(result.state_declarations)

    ctx = EvaluationContext(
        get_state=lambda name: state.get(name, None),
        resolve_ref=lambda name: None,
        library=LIBRARY,
        on_error=runtime_errors.append,
    )
    tree = evaluate_root(result.root, ctx) if result.root is not None else None
    all_errors = [*result.meta.errors, *runtime_errors]
    return {
        "tree": tree,
        "root": _summarize(tree, lambda ast: evaluate(ast, ctx)),
        "errors": [{"code": e.code, "statementId": e.statement_id} for e in all_errors],
        "errorObjects": [e.to_dict() for e in all_errors],
        "unresolved": result.meta.unresolved,
        "orphans": result.meta.orphaned,
        "incomplete": result.meta.incomplete,
        "state": result.state_declarations,
    }


def _same(a: Any, b: Any) -> bool:
    return json.loads(json.dumps(a, default=str)) == json.loads(json.dumps(b, default=str))


def _claims(expected: list[dict[str, Any]], actual: list[dict[str, Any]]) -> bool:
    pool = list(actual)
    for exp in sorted(expected, key=lambda d: len(d), reverse=True):
        idx = next(
            (i for i, act in enumerate(pool) if all(_same(v, act.get(k)) for k, v in exp.items())),
            -1,
        )
        if idx == -1:
            return False
        pool.pop(idx)
    return True


def _check_case(case_id: str, expected: dict[str, Any], result: ParseResult, statements: list[str] | None = None) -> list[str]:
    actual = {**_evaluate_result(result), "statements": statements}
    diffs: list[str] = []
    optional = {"state", "statements", "errorObjects"}
    for key in ("root", "errors", "unresolved", "orphans", "incomplete", "state", "statements", "errorObjects"):
        if key in optional and key not in expected:
            continue
        w = expected.get(key)
        g = actual.get(key)
        if key == "errors":
            ok = isinstance(w, list) and isinstance(g, list) and len(w) == len(g) and _claims(w, g)
        elif key == "errorObjects":
            ok = isinstance(w, list) and isinstance(g, list) and _claims(w, g)
        elif key in ("unresolved", "orphans"):
            ok = _same(sorted(set(w or [])), sorted(set(g or [])))
        else:
            ok = _same(w, g)
        if not ok:
            diffs.append(f"{key}: expected {json.dumps(w)}, got {json.dumps(g)}")

    if "-roundtrip-" in case_id and actual["tree"] is not None:
        text = json_to_openui(actual["tree"], LIBRARY)
        again = _evaluate_result(create_parser(LIBRARY).parse(text))["root"]
        if not _same(again, expected.get("root")):
            diffs.append(f"roundtrip: {text!r} parsed to {json.dumps(again)}")
    return diffs


def _discover_cases() -> list[tuple[str, Path]]:
    cases: list[tuple[str, Path]] = []
    for area_dir in sorted(FIXTURES_DIR.iterdir()):
        if not area_dir.is_dir():
            continue
        for case_dir in sorted(area_dir.iterdir()):
            if case_dir.is_dir():
                cases.append((f"{area_dir.name}/{case_dir.name}", case_dir))
    return cases


CASES = _discover_cases()


@pytest.mark.parametrize("case_id,case_dir", CASES, ids=[c[0] for c in CASES])
def test_conformance_fixture(case_id: str, case_dir: Path) -> None:
    files = {p.name: p.read_text(encoding="utf-8") for p in case_dir.iterdir() if p.is_file()}

    if "validation.json" in files:
        data = json.loads(files["validation.json"])
        diffs = []
        for idx, c in enumerate(data["cases"]):
            err = validate_field(c["value"], parse_structured_rules(c["rules"]))
            if (err is None) != bool(c["valid"]):
                diffs.append(f"case {idx} {c['rules']} {c['value']!r}: got {err!r}")
        assert not diffs, "\n".join(diffs)
        return

    expected = json.loads(files["expected.json"])
    parser = create_parser(LIBRARY)

    if "chunks.json" in files:
        chunks = json.loads(files["chunks.json"])
        sp = create_streaming_parser(LIBRARY)
        for idx, ch in enumerate(chunks):
            sp.push(ch, is_complete=(idx == len(chunks) - 1))
        stream_diffs = [f"streamed {d}" for d in _check_case(case_id, expected, sp.get_result(True))]
        batch_diffs = [f"batch {d}" for d in _check_case(case_id, expected, parser.parse("".join(chunks)))]
        all_diffs = stream_diffs + batch_diffs
        assert not all_diffs, "\n".join(all_diffs)
        return

    if "patch.oui" in files:
        merged = merge_statements(files["input.oui"], files["patch.oui"])
        stmts = [rs.id for rs in split_statements(tokenize(merged))]
        diffs = _check_case(case_id, expected, parser.parse(merged), stmts)
        assert not diffs, "\n".join(diffs)
        return

    diffs = _check_case(case_id, expected, parser.parse(files["input.oui"]))
    assert not diffs, "\n".join(diffs)
