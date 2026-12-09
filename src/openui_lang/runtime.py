"""Full RendererRuntime for OpenUI Lang 1.1: Queries, Mutations, Actions, and Reactive Evaluation."""

from __future__ import annotations

import asyncio
import copy
import inspect
import json
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from .coercion import to_js_string, to_number
from .evaluator import EvaluationContext, evaluate, evaluate_root
from .library import Library
from .parser import Parser, StreamingParser, _collect_query_reads, _find_query_cycles
from .store import StateStore, create_store
from .types import (
    ActionEvent,
    ActionPlan,
    ActionStep,
    ElementNode,
    MutationStatementInfo,
    OpenUIError,
    ParseResult,
    QueryStatementInfo,
    ToolProvider,
)


@dataclass
class QueryEntry:
    info: QueryStatementInfo
    tool_name: str | None = None
    args: Any = None
    result: Any = None
    has_data: bool = False
    loading: bool = False
    refetching: bool = False
    error: str | None = None
    last_args_key: str | None = None
    request_seq: int = 0
    in_flight: bool = False


@dataclass
class MutationEntry:
    info: MutationStatementInfo
    status: str = "idle"  # idle | loading | success | error
    data: Any = None
    error: str | None = None


class RendererRuntime:
    """Headless reactive runtime managing parsing, queries, mutations, state, and actions."""

    def __init__(
        self,
        *,
        library: Library | dict[str, Any],
        tool_provider: ToolProvider | None = None,
        on_action: Callable[[ActionEvent], Any] | None = None,
        on_errors: Callable[[list[OpenUIError]], Any] | None = None,
        on_update: Callable[[], Any] | None = None,
        initial_state: dict[str, Any] | None = None,
    ) -> None:
        self.library = library if isinstance(library, Library) else None
        self._raw_library = library
        self.tool_provider = tool_provider
        self.on_action = on_action
        self.on_errors = on_errors
        self.on_update = on_update

        self.store: StateStore = create_store(initial_state=initial_state, on_change=self._on_store_change)
        self._parser = Parser(library)
        self._streaming_parser = StreamingParser(library)
        self._is_streaming = False
        self._last_raw_text = ""

        self.parse_result: ParseResult = ParseResult()
        self.evaluated_root: ElementNode | None = None
        self.queries: dict[str, QueryEntry] = {}
        self.mutations: dict[str, MutationEntry] = {}
        self.runtime_errors: list[OpenUIError] = []
        self._last_emitted_errors_json: str = "[]"
        self._refresh_tasks: dict[str, asyncio.Task[Any]] = {}
        self._bg_tasks: set[asyncio.Task[Any]] = set()
        self._unmounted = False

    def _on_store_change(self) -> None:
        if self._unmounted:
            return
        self._re_evaluate()
        if not self._is_streaming:
            self._schedule_queries()
        if self.on_update:
            self.on_update()

    def set_tools(self, tool_provider: ToolProvider | None) -> None:
        self.tool_provider = tool_provider
        if not self._is_streaming and self.queries:
            self._schedule_queries(force=True)

    def update(
        self,
        *,
        response: str,
        is_streaming: bool = False,
        tool_provider: ToolProvider | None = None,
    ) -> ElementNode | None:
        if tool_provider is not None:
            self.tool_provider = tool_provider

        was_streaming = self._is_streaming
        self._is_streaming = is_streaming
        self._last_raw_text = response

        if is_streaming:
            if not was_streaming:
                # Stream started: clear errors and emit empty if needed (§8.3)
                self.runtime_errors.clear()
                self._emit_errors_if_changed([])
                self._streaming_parser = StreamingParser(self._raw_library)
            res = self._streaming_parser.set(response, is_complete=False)
        else:
            if was_streaming:
                res = self._streaming_parser.set(response, is_complete=True)
            else:
                res = self._parser.parse(response)

        self.parse_result = res
        self.store.apply_declarations(res.state_declarations)

        # Sync queries & mutations
        new_queries: dict[str, QueryEntry] = {}
        for qinfo in res.query_statements:
            prev = self.queries.get(qinfo.statement_id)
            if prev is not None:
                prev.info = qinfo
                new_queries[qinfo.statement_id] = prev
            else:
                new_queries[qinfo.statement_id] = QueryEntry(info=qinfo)
        self.queries = new_queries

        new_muts: dict[str, MutationEntry] = {}
        for minfo in res.mutation_statements:
            prev_m = self.mutations.get(minfo.statement_id)
            if prev_m is not None:
                prev_m.info = minfo
                new_muts[minfo.statement_id] = prev_m
            else:
                new_muts[minfo.statement_id] = MutationEntry(info=minfo)
        self.mutations = new_muts

        self._re_evaluate()
        if not is_streaming:
            self._schedule_queries()
            self._emit_errors_if_changed(self.all_errors)
        return self.evaluated_root

    def push_chunk(self, chunk: str, *, is_complete: bool = False) -> ElementNode | None:
        return self.update(response=self._last_raw_text + chunk, is_streaming=not is_complete)

    def _make_eval_ctx(self) -> EvaluationContext:
        def resolve_ref(name: str) -> Any:
            if name in self.queries:
                qe = self.queries[name]
                if qe.has_data:
                    return qe.result
                # Fall back to defaults
                if qe.info.defaults_ast is not None:
                    return evaluate(qe.info.defaults_ast, self._make_eval_ctx())
                return None
            if name in self.mutations:
                me = self.mutations[name]
                return {"status": me.status, "data": me.data, "error": me.error}
            return None

        return EvaluationContext(
            get_state=self.store.get,
            resolve_ref=resolve_ref,
            library=self.library,
            on_error=self._add_runtime_error,
        )

    @property
    def evaluation_context(self) -> EvaluationContext:
        return self._make_eval_ctx()

    def _add_runtime_error(self, err: OpenUIError) -> None:
        self.runtime_errors.append(err)

    def _re_evaluate(self) -> None:
        self.runtime_errors.clear()
        ctx = self._make_eval_ctx()
        self.evaluated_root = evaluate_root(self.parse_result.root, ctx)
        if not self._is_streaming:
            self._emit_errors_if_changed(self.all_errors)

    @property
    def all_errors(self) -> list[OpenUIError]:
        return [*self.parse_result.meta.errors, *self.runtime_errors]

    def _emit_errors_if_changed(self, errs: list[OpenUIError]) -> None:
        payload = json.dumps([e.to_dict() for e in errs], sort_keys=True)
        if payload != self._last_emitted_errors_json:
            self._last_emitted_errors_json = payload
            if self.on_errors:
                self.on_errors(errs)

    def _cycle_ids(self) -> set[str]:
        cycles = _find_query_cycles([q.info for q in self.queries.values()])
        blocked: set[str] = set()
        for c in cycles:
            blocked.update(c)
        # Any query waiting on a blocked query is also blocked
        changed = True
        while changed:
            changed = False
            for qid, qe in self.queries.items():
                if qid not in blocked and any(w in blocked for w in (qe.info.wait_for or [])):
                    blocked.add(qid)
                    changed = True
        return blocked

    def _schedule_queries(self, *, force: bool = False) -> None:
        if self._unmounted or self._is_streaming:
            return
        blocked = self._cycle_ids()
        for qid, qe in self.queries.items():
            if qid in blocked:
                continue
            wait_for = qe.info.wait_for or []
            if any(
                (w in self.queries and (not self.queries[w].has_data or self.queries[w].error is not None))
                for w in wait_for
            ):
                continue

            ctx = self._make_eval_ctx()
            tool_name = to_js_string(evaluate(qe.info.tool_ast, ctx)) if qe.info.tool_ast is not None else ""
            args_val = evaluate(qe.info.args_ast, ctx) if qe.info.args_ast is not None else {}
            if not isinstance(args_val, dict):
                args_val = {}
            args_key = json.dumps({"tool": tool_name, "args": args_val}, sort_keys=True, default=str)

            if force or qe.last_args_key != args_key:
                qe.last_args_key = args_key
                qe.tool_name = tool_name
                qe.args = args_val
                self._launch_query(qid, tool_name, args_val)

            # Refresh timer
            if qe.info.refresh_ast is not None and qid not in self._refresh_tasks:
                sec = to_number(evaluate(qe.info.refresh_ast, ctx))
                if sec > 0:
                    try:
                        loop = asyncio.get_running_loop()
                        self._refresh_tasks[qid] = loop.create_task(self._refresh_loop(qid, sec))
                    except RuntimeError:
                        pass

    async def _refresh_loop(self, qid: str, interval_sec: float) -> None:
        try:
            while not self._unmounted and qid in self.queries:
                await asyncio.sleep(interval_sec)
                if self._unmounted or qid not in self.queries:
                    break
                qe = self.queries[qid]
                if not qe.in_flight and qe.tool_name:
                    await self._run_query_now(qid, qe.tool_name, qe.args or {})
        except asyncio.CancelledError:
            pass

    def _launch_query(self, qid: str, tool_name: str, args: dict[str, Any]) -> None:
        try:
            loop = asyncio.get_running_loop()
            task = loop.create_task(self._run_query_now(qid, tool_name, args))
            self._bg_tasks.add(task)
            task.add_done_callback(self._bg_tasks.discard)
        except RuntimeError:
            pass

    async def _call_tool(self, tool_name: str, args: dict[str, Any]) -> Any:
        if self.tool_provider is None:
            raise KeyError(tool_name)
        if isinstance(self.tool_provider, dict):
            if tool_name not in self.tool_provider:
                raise KeyError(tool_name)
            fn = self.tool_provider[tool_name]
            res = fn(args)
        else:
            res = self.tool_provider(tool_name, args)
        if inspect.isawaitable(res):
            return await res
        return res

    async def _run_query_now(self, qid: str, tool_name: str, args: dict[str, Any]) -> None:
        qe = self.queries.get(qid)
        if qe is None:
            return
        qe.request_seq += 1
        seq = qe.request_seq
        qe.in_flight = True
        qe.loading = not qe.has_data
        qe.refetching = qe.has_data
        qe.error = None

        try:
            res = await self._call_tool(tool_name, copy.deepcopy(args))
            if self._unmounted or seq != qe.request_seq:
                return  # Discard stale response (§6.1)
            qe.result = res
            qe.has_data = True
            qe.error = None
        except KeyError:
            if seq != qe.request_seq:
                return
            avail = list(self.tool_provider.keys()) if isinstance(self.tool_provider, dict) else []
            qe.error = f'Tool "{tool_name}" not found'
            self.runtime_errors.append(
                OpenUIError(
                    source="query",
                    code="tool-not-found",
                    message=f'Unknown tool "{tool_name}"',
                    statement_id=qid,
                    tool_name=tool_name,
                    hint=f"Available tools: {', '.join(avail)}" if avail else "No tools registered",
                )
            )
        except Exception as exc:
            if seq != qe.request_seq:
                return
            qe.error = str(exc)
            self.runtime_errors.append(
                OpenUIError(
                    source="query",
                    code="tool-error",
                    message=str(exc),
                    statement_id=qid,
                    tool_name=tool_name,
                )
            )
        finally:
            if seq == qe.request_seq:
                qe.in_flight = False
                qe.loading = False
                qe.refetching = False
                self._re_evaluate()
                self._schedule_queries()
                if self.on_update:
                    self.on_update()

    async def _run_mutation_now(self, mid: str) -> bool:
        me = self.mutations.get(mid)
        if me is None or me.status == "loading":
            return False  # Reject concurrent run (§6.2)

        ctx = self._make_eval_ctx()
        tool_name = to_js_string(evaluate(me.info.tool_ast, ctx)) if me.info.tool_ast is not None else ""
        args_val = evaluate(me.info.args_ast, ctx) if me.info.args_ast is not None else {}
        if not isinstance(args_val, dict):
            args_val = {}

        me.status = "loading"
        me.error = None
        self._re_evaluate()
        if self.on_update:
            self.on_update()

        try:
            res = await self._call_tool(tool_name, copy.deepcopy(args_val))
            me.status = "success"
            me.data = res
            me.error = None
            return True
        except KeyError:
            avail = list(self.tool_provider.keys()) if isinstance(self.tool_provider, dict) else []
            me.status = "error"
            me.error = f'Tool "{tool_name}" not found'
            self.runtime_errors.append(
                OpenUIError(
                    source="mutation",
                    code="tool-not-found",
                    message=f'Unknown tool "{tool_name}"',
                    statement_id=mid,
                    tool_name=tool_name,
                    hint=f"Available tools: {', '.join(avail)}" if avail else "No tools registered",
                )
            )
            return False
        except Exception as exc:
            me.status = "error"
            me.error = str(exc)
            self.runtime_errors.append(
                OpenUIError(
                    source="mutation",
                    code="tool-error",
                    message=str(exc),
                    statement_id=mid,
                    tool_name=tool_name,
                )
            )
            return False
        finally:
            self._re_evaluate()
            if self.on_update:
                self.on_update()

    async def trigger_action(
        self,
        label: str,
        form_name: str | None,
        action: ActionPlan | None,
    ) -> None:
        """Execute an ActionPlan or default continue_conversation (§6.3)."""
        if action is None:
            evt: ActionEvent = {
                "type": "continue_conversation",
                "humanFriendlyMessage": label,
            }
            if form_name:
                evt["formName"] = form_name
            fs = self.store.get_form_state(form_name)
            if fs is not None:
                evt["formState"] = fs
            if self.on_action:
                res = self.on_action(evt)
                if inspect.isawaitable(res):
                    await res
            return

        for step in action.steps:
            if step.type == "set":
                ctx = self._make_eval_ctx()
                val = evaluate(step.value_ast, ctx)
                self.store.set(step.target, val, notify=True)
            elif step.type == "reset":
                self.store.reset(step.targets, notify=True)
            elif step.type == "run":
                sid = step.statement_id
                if sid in self.mutations:
                    ok = await self._run_mutation_now(sid)
                    if not ok:
                        break  # Failed mutation stops remaining actions (§6.3)
                elif sid in self.queries:
                    qe = self.queries[sid]
                    ctx = self._make_eval_ctx()
                    tname = to_js_string(evaluate(qe.info.tool_ast, ctx)) if qe.info.tool_ast is not None else ""
                    qargs = evaluate(qe.info.args_ast, ctx) if qe.info.args_ast is not None else {}
                    if not isinstance(qargs, dict):
                        qargs = {}
                    qe.tool_name = tname
                    qe.args = qargs
                    self._launch_query(sid, tname, qargs)
            elif step.type == "continue_conversation":
                evt = {
                    "type": "continue_conversation",
                    "humanFriendlyMessage": step.message,
                }
                if step.context is not None:
                    evt["params"] = {"context": step.context}
                if form_name:
                    evt["formName"] = form_name
                fs = self.store.get_form_state(form_name)
                if fs is not None:
                    evt["formState"] = fs
                if self.on_action:
                    res = self.on_action(evt)
                    if inspect.isawaitable(res):
                        await res
            elif step.type == "open_url":
                evt = {
                    "type": "open_url",
                    "humanFriendlyMessage": "",
                    "params": {"url": step.url},
                }
                if form_name:
                    evt["formName"] = form_name
                fs = self.store.get_form_state(form_name)
                if fs is not None:
                    evt["formState"] = fs
                if self.on_action:
                    res = self.on_action(evt)
                    if inspect.isawaitable(res):
                        await res
            elif step.type == "custom":
                evt = {
                    "type": step.name,
                    "humanFriendlyMessage": "",
                    "params": copy.deepcopy(step.params),
                }
                if form_name:
                    evt["formName"] = form_name
                fs = self.store.get_form_state(form_name)
                if fs is not None:
                    evt["formState"] = fs
                if self.on_action:
                    res = self.on_action(evt)
                    if inspect.isawaitable(res):
                        await res

    async def settled(self) -> None:
        """Wait for all pending background query tasks to finish."""
        while True:
            pending = [t for t in self._bg_tasks if not t.done()]
            if not pending:
                break
            await asyncio.gather(*pending, return_exceptions=True)
            await asyncio.sleep(0)

    def unmount(self) -> None:
        self._unmounted = True
        for t in self._refresh_tasks.values():
            t.cancel()
        self._refresh_tasks.clear()
        for t in self._bg_tasks:
            t.cancel()
        self._bg_tasks.clear()
