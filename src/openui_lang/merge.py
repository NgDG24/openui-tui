"""Incremental edit-mode statement merging and GC (§7)."""

from __future__ import annotations

from .lexer import tokenize
from .parser import _walk_ast
from .preprocess import extract_fences, prepare_source, strip_comments
from .statements import split_statements
from .expressions import parse_expression
from .tokens import T
from .types import ASTNode, CompNode, NullNode, RefNode


def _stmt_texts(prepared: str) -> tuple[list[str], dict[str, str]]:
    """Split prepared source into (ordered_ids, id -> exact_source_text)."""
    tokens = tokenize(prepared)
    raw_stmts = split_statements(tokens)
    order: list[str] = []
    texts: dict[str, str] = {}
    for i, rs in enumerate(raw_stmts):
        start = rs.start
        end = raw_stmts[i + 1].start if i + 1 < len(raw_stmts) else len(prepared)
        chunk = prepared[start:end].strip()
        if rs.id in texts:
            order.remove(rs.id)
        order.append(rs.id)
        texts[rs.id] = chunk
    return order, texts


def _collect_refs_in_ast(node: ASTNode) -> list[str]:
    refs: list[str] = []
    seen: set[str] = set()

    def _visit(cur: ASTNode) -> None:
        if isinstance(cur, RefNode) and cur.n not in seen:
            seen.add(cur.n)
            refs.append(cur.n)

    _walk_ast(node, _visit)
    return refs


def merge_statements(base_text: str, patch_text: str) -> str:
    """Merge an incremental OpenUI Lang patch into base_text (§7)."""
    base_prep = prepare_source(base_text)
    # If patch contains prose + fenced patch, only the fenced part is merged (§7)
    patch_prep = strip_comments(extract_fences(patch_text)).strip()

    base_order, base_map = _stmt_texts(base_prep)
    patch_order, patch_map = _stmt_texts(patch_prep)

    merged_order = list(base_order)
    merged_map = dict(base_map)

    for sid in patch_order:
        p_src = patch_map[sid]
        expr = parse_expression(split_statements(tokenize(p_src))[0].tokens)
        if isinstance(expr, NullNode):
            # Top-level `name = null` deletes the statement (§7)
            if sid in merged_map:
                merged_map.pop(sid, None)
                merged_order.remove(sid)
            continue
        if sid in merged_map:
            merged_map[sid] = p_src
        else:
            merged_order.append(sid)
            merged_map[sid] = p_src

    # Reachability GC when `root` exists (§7)
    if "root" in merged_map:
        parsed_asts: dict[str, tuple[str, ASTNode]] = {}
        for sid in merged_order:
            rs = split_statements(tokenize(merged_map[sid]))[0]
            expr = parse_expression(rs.tokens)
            if isinstance(expr, CompNode) and expr.name == "Query":
                kind = "query"
            elif isinstance(expr, CompNode) and expr.name == "Mutation":
                kind = "mutation"
            elif rs.id_token_type == T.StateVar:
                kind = "state"
            else:
                kind = "value"
            parsed_asts[sid] = (kind, expr)

        reachable: set[str] = set()
        queue: list[str] = ["root"]
        # Queries and state declarations are always kept; query/mutation args keep referenced statements alive
        for sid, (kind, _) in parsed_asts.items():
            if kind in ("state", "query", "mutation"):
                queue.append(sid)

        while queue:
            cur = queue.pop(0)
            if cur in reachable or cur not in parsed_asts:
                continue
            reachable.add(cur)
            for ref in _collect_refs_in_ast(parsed_asts[cur][1]):
                if ref not in reachable:
                    queue.append(ref)

        merged_order = [sid for sid in merged_order if sid in reachable]

    return "\n".join(merged_map[sid] for sid in merged_order)
