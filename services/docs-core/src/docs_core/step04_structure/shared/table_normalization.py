"""规范表格输入的续表去重。

MinerU 有时会把多页长表放进前一个节点的 ``table_html``，同时又在后续页生成
独立的续表节点。定位器若把这份放大的前节点继续向后续页映射，就会让同一个物理
单元格被两个节点同时占有。这里在定位之前做一次保守的结构规范化：

- 只处理仍是原样的 ``table_html``（规范的文本/网格真相源）；
- 只有后续表中**整张表的所有行**按顺序恰好拼成前节点的一个后缀时才裁剪；
- 后表节点保留自身页面与内容，前节点只保留属于它起始页的前缀行；
- 同步重建 ``content_json.html``、``plain_text``、``table_semantics``，不留下
  只改了 HTML 或只改了单元格的“半套真相”。
"""
from __future__ import annotations

from html import escape
from typing import Any, Dict, List, Sequence, Tuple

from docs_core.step04_structure.shared.table_cells import (
    clean_cell_text,
    parse_table_grid,
    table_html_to_plain_text,
)


TABLE_NORMALIZATION_VERSION = "1.0.0"
_DERIVED_TABLE_CELL_KEYS = (
    "table_cells",
    "table_cells_source",
    "table_cells_confidence",
    "table_cells_layout_status",
    "table_cells_unpositioned_count",
    "table_cells_unpositioned_nonempty_count",
    "table_cells_status_reasons",
    "table_cells_physical_row_limit",
    "table_cells_visible_logical_count",
    "table_semantics",
)


def _row_signatures(grid: Dict[str, Any]) -> List[Tuple[str, ...]]:
    """逐行文本签名；故意忽略 rowspan/colspan，续表的合并写法可能不同。"""
    rows_count = int(grid.get("rows_count") or 0)
    buckets: List[List[Tuple[int, str]]] = [[] for _ in range(rows_count)]
    for cell in grid.get("cells") or []:
        row = int(cell.get("row") or 0)
        if 0 <= row < rows_count:
            buckets[row].append((int(cell.get("col") or 0), clean_cell_text(cell.get("text"))))
    return [tuple(text for _, text in sorted(row)) for row in buckets]


def _serialize_grid(
    cells: Sequence[Dict[str, Any]],
    *,
    rows_count: int,
) -> str:
    """把已裁剪的逻辑网格写回最小、可再次解析的规范 HTML。"""
    by_row: Dict[int, List[Dict[str, Any]]] = {row: [] for row in range(rows_count)}
    for cell in cells:
        row = int(cell.get("row") or 0)
        if 0 <= row < rows_count:
            by_row[row].append(cell)
    parts = ["<table>"]
    for row in range(rows_count):
        parts.append("<tr>")
        for cell in sorted(by_row[row], key=lambda item: int(item.get("col") or 0)):
            attrs = ""
            rowspan = int(cell.get("rowspan") or 1)
            colspan = int(cell.get("colspan") or 1)
            if rowspan > 1:
                attrs += f' rowspan="{rowspan}"'
            if colspan > 1:
                attrs += f' colspan="{colspan}"'
            text = escape(str(cell.get("text") or ""), quote=False)
            parts.append(f"<td{attrs}>{text}</td>")
        parts.append("</tr>")
    parts.append("</table>")
    return "".join(parts)


def _find_suffix_tiling(
    parent_signatures: Sequence[Tuple[str, ...]],
    candidates: Sequence[Tuple[int, int, Sequence[Tuple[str, ...]]]],
    *,
    expected_first_page: int,
) -> Tuple[int, List[int]] | None:
    """找最早的行边界，使前节点的整个后缀由若干完整后表按原顺序拼成。"""
    total = len(parent_signatures)

    def solve(target: Sequence[Tuple[str, ...]]) -> List[int] | None:
        memo: Dict[Tuple[int, int], Tuple[int, ...] | None] = {}

        def walk(
            position: int,
            first_candidate: int,
            last_page: int | None,
        ) -> Tuple[int, ...] | None:
            key = (position, first_candidate, last_page or -1)
            if key in memo:
                return memo[key]
            if position == len(target):
                return ()
            for candidate_pos in range(first_candidate, len(candidates)):
                _, page, signatures = candidates[candidate_pos]
                if last_page is None:
                    if page != expected_first_page:
                        continue
                elif page not in (last_page, last_page + 1):
                    continue
                size = len(signatures)
                if size and tuple(target[position:position + size]) == tuple(signatures):
                    rest = walk(position + size, candidate_pos + 1, page)
                    if rest is not None:
                        memo[key] = (candidate_pos,) + rest
                        return memo[key]
            memo[key] = None
            return None

        result = walk(0, 0, None)
        return list(result) if result is not None else None

    for cut in range(1, total):
        chosen = solve(parent_signatures[cut:])
        if chosen:
            return cut, [candidates[index][0] for index in chosen]
    return None


def _drop_derived_cell_outputs(node: Dict[str, Any]) -> None:
    for key in _DERIVED_TABLE_CELL_KEYS:
        node.pop(key, None)


def normalize_graph_nodes_table_continuations(
    nodes: Sequence[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """裁掉前节点中已由完整后续表节点承载的重复后缀行。

    只在**整张后表**的文本行签名恰好拼成前节点后缀时裁剪；不做模糊匹配，也不
    删除后表。因而每个物理页/续表段只有一个规范归属，定位器随后面对的输入不再
    同时包含两份相同内容。
    """
    stats: Dict[str, Any] = {
        "version": TABLE_NORMALIZATION_VERSION,
        "tables_scanned": 0,
        "normalized_nodes": 0,
        "trimmed_rows": 0,
        "trimmed_cells": 0,
        "trimmed_nonempty_cells": 0,
        "continuations": [],
    }
    if not nodes:
        return [], stats

    updated = [dict(node) for node in nodes]
    grids: Dict[int, Dict[str, Any]] = {}
    signatures: Dict[int, List[Tuple[str, ...]]] = {}
    for index, node in enumerate(updated):
        if str(node.get("block_type") or "").strip() != "table":
            continue
        stats["tables_scanned"] += 1
        grid = parse_table_grid(str(node.get("table_html") or ""))
        if not grid.get("cells") or not grid.get("rows_count"):
            continue
        grids[index] = grid
        signatures[index] = _row_signatures(grid)

    changed: List[int] = []
    for index in sorted(grids):
        parent = updated[index]
        parent_grid = grids[index]
        parent_signatures = signatures[index]
        parent_page = int(parent.get("page_idx") or 0)
        candidates: List[Tuple[int, int, Sequence[Tuple[str, ...]]]] = []
        for child_index in range(index + 1, len(updated)):
            if child_index not in grids:
                continue
            child = updated[child_index]
            child_page = int(child.get("page_idx") or 0)
            if child_page <= parent_page:
                continue
            candidates.append((child_index, child_page, signatures[child_index]))
        found = _find_suffix_tiling(
            parent_signatures,
            candidates,
            expected_first_page=parent_page + 1,
        )
        if not found:
            continue
        cut, owner_indices = found
        old_cells = parent_grid.get("cells") or []
        removed_cells = [cell for cell in old_cells if int(cell.get("row") or 0) >= cut]
        if not removed_cells:
            continue
        kept_cells: List[Dict[str, Any]] = []
        for cell in old_cells:
            row = int(cell.get("row") or 0)
            if row >= cut:
                continue
            item = dict(cell)
            rowspan = max(1, int(item.get("rowspan") or 1))
            item["rowspan"] = min(rowspan, cut - row)
            kept_cells.append(item)
        normalized = dict(parent)
        _drop_derived_cell_outputs(normalized)
        old_html = str(parent.get("table_html") or "")
        new_html = _serialize_grid(kept_cells, rows_count=cut)
        normalized["table_html"] = new_html
        content = normalized.get("content_json")
        if isinstance(content, dict):
            content = dict(content)
            content["html"] = new_html
            normalized["content_json"] = content
        normalized["plain_text"] = table_html_to_plain_text(new_html)
        normalized["table_continuation_normalization"] = {
            "version": TABLE_NORMALIZATION_VERSION,
            "original_row_count": int(parent_grid.get("rows_count") or 0),
            "original_cell_count": len(old_cells),
            "normalized_row_count": cut,
            "removed_row_count": int(parent_grid.get("rows_count") or 0) - cut,
            "removed_cell_count": len(removed_cells),
            "owner_uids": [str(updated[owner].get("id") or "") for owner in owner_indices],
        }
        updated[index] = normalized
        changed.append(index)
        stats["normalized_nodes"] += 1
        stats["trimmed_rows"] += int(parent_grid.get("rows_count") or 0) - cut
        stats["trimmed_cells"] += len(removed_cells)
        stats["trimmed_nonempty_cells"] += sum(
            1 for cell in removed_cells if clean_cell_text(cell.get("text"))
        )
        stats["continuations"].append({
            "parent_uid": str(parent.get("id") or ""),
            "owner_uids": [str(updated[owner].get("id") or "") for owner in owner_indices],
            "removed_rows": int(parent_grid.get("rows_count") or 0) - cut,
        })
        if old_html == new_html:  # pragma: no cover - defensive invariant
            raise AssertionError("normalization did not change table_html")

    if changed:
        from docs_core.step04_structure.shared.table_semantics import (
            enrich_graph_nodes_table_semantics,
        )

        updated, _ = enrich_graph_nodes_table_semantics(updated)
    return updated, stats


__all__ = [
    "TABLE_NORMALIZATION_VERSION",
    "normalize_graph_nodes_table_continuations",
]
