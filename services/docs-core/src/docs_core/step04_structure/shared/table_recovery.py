"""Recover table HTML from other artifacts of the same MinerU parse.

``content_list_v2.json`` is the primary structured source, but some MinerU
variants emit table entries whose ``content.html`` is empty while the same
table is still present in the legacy content list, ``middle.json`` or the raw
Markdown.  Losing that HTML also loses table text, semantics and cell-level
coordinates.  This module fills only missing/unusable table HTML and never
replaces an already usable primary payload.
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .table_cells import clean_cell_text, parse_table_grid


SOURCE_CONTENT_LIST_V2 = "content_list_v2"
SOURCE_CONTENT_LIST_V1 = "content_list_v1"
SOURCE_MIDDLE_PARA = "middle_para"
SOURCE_RAW_MARKDOWN = "raw_markdown"
SOURCE_MIDDLE_PREPROC = "middle_preproc"

_HTML_TABLE_RE = re.compile(r"<table\b[^>]*>.*?</table\s*>", re.IGNORECASE | re.DOTALL)


def table_html_is_usable(html: Any) -> bool:
    """A real table must contain parsed cells with text (or embedded media)."""
    if not isinstance(html, str) or not html.strip():
        return False
    grid = parse_table_grid(html)
    cells = grid.get("cells") or []
    if not cells:
        return False
    return any(clean_cell_text(cell.get("text")) for cell in cells) or "<img" in html.lower()


def _first_usable(*values: Any) -> str:
    for value in values:
        if table_html_is_usable(value):
            return str(value).strip()
    return ""


def _table_fingerprint(html: str) -> Tuple[Tuple[int, int, int, int, str], ...]:
    grid = parse_table_grid(html)
    return tuple(
        (
            int(cell["row"]),
            int(cell["col"]),
            int(cell["rowspan"]),
            int(cell["colspan"]),
            clean_cell_text(cell.get("text")),
        )
        for cell in grid["cells"]
    )


def _block_type(block: Dict[str, Any]) -> str:
    return str(block.get("type") or block.get("block_type") or "").strip().lower()


def _finite_bbox(raw_bbox: Any) -> Optional[Tuple[float, float, float, float]]:
    if not isinstance(raw_bbox, (list, tuple)) or len(raw_bbox) < 4:
        return None
    try:
        x1, y1, x2, y2 = [float(value) for value in raw_bbox[:4]]
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(value) for value in (x1, y1, x2, y2)):
        return None
    if x2 <= x1 or y2 <= y1:
        return None
    return x1, y1, x2, y2


def _normalize_bbox(
    raw_bbox: Any,
    *,
    page_size: Optional[Tuple[float, float]] = None,
    relative_to_1000: bool = False,
) -> Optional[Tuple[float, float, float, float]]:
    bbox = _finite_bbox(raw_bbox)
    if bbox is None:
        return None
    if relative_to_1000:
        return tuple(value / 1000.0 for value in bbox)  # type: ignore[return-value]
    if not page_size or page_size[0] <= 0 or page_size[1] <= 0:
        return None
    return (
        bbox[0] / page_size[0],
        bbox[1] / page_size[1],
        bbox[2] / page_size[0],
        bbox[3] / page_size[1],
    )


def _bbox_iou(
    first: Optional[Tuple[float, float, float, float]],
    second: Optional[Tuple[float, float, float, float]],
) -> float:
    if first is None or second is None:
        return 0.0
    ix1, iy1 = max(first[0], second[0]), max(first[1], second[1])
    ix2, iy2 = min(first[2], second[2]), min(first[3], second[3])
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    intersection = iw * ih
    if intersection <= 0:
        return 0.0
    area_first = max(0.0, first[2] - first[0]) * max(0.0, first[3] - first[1])
    area_second = max(0.0, second[2] - second[0]) * max(0.0, second[3] - second[1])
    union = area_first + area_second - intersection
    return intersection / union if union > 0 else 0.0


def _norm_caption(value: Any) -> str:
    return re.sub(r"\s+", "", str(value or "")).strip().lower()


def _iter_table_html_fragments(node: Any) -> Iterable[str]:
    if isinstance(node, dict):
        for key, value in node.items():
            if (
                str(key).lower() in {"html", "table_html", "table_body"}
                and isinstance(value, str)
                and table_html_is_usable(value)
            ):
                yield value.strip()
            elif isinstance(value, (dict, list)):
                yield from _iter_table_html_fragments(value)
    elif isinstance(node, list):
        for item in node:
            yield from _iter_table_html_fragments(item)


def _html_content_rank(html: str) -> Tuple[int, int, int]:
    grid = parse_table_grid(html)
    cells = grid.get("cells") or []
    return (
        sum(1 for cell in cells if clean_cell_text(cell.get("text"))),
        int(grid.get("rows_count") or 0) * int(grid.get("cols_count") or 0),
        len(html),
    )


def _best_nested_table_html(block: Dict[str, Any]) -> str:
    fragments = list(_iter_table_html_fragments(block))
    if not fragments:
        return ""
    return max(fragments, key=_html_content_rank)


def _iter_span_texts(node: Any) -> Iterable[str]:
    if isinstance(node, dict):
        content = node.get("content")
        if isinstance(content, str) and content.strip():
            yield content
        for key in ("lines", "spans", "blocks"):
            value = node.get(key)
            if isinstance(value, (dict, list)):
                yield from _iter_span_texts(value)
    elif isinstance(node, list):
        for item in node:
            yield from _iter_span_texts(item)


def _middle_table_caption(block: Dict[str, Any]) -> str:
    captions: List[str] = []
    for child in block.get("blocks") or []:
        if isinstance(child, dict) and _block_type(child) in {"table_caption", "caption"}:
            text = "".join(_iter_span_texts(child)).strip()
            if text:
                captions.append(text)
    return " ".join(captions).strip()


def _read_json(path: Path) -> Any:
    if not path.is_file():
        return None
    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return None


def _iter_middle_pages(
    middle_payload: Any,
    page_size_map: Optional[Dict[int, Tuple[float, float]]],
) -> Iterable[Tuple[int, Dict[str, Any], Optional[Tuple[float, float]]]]:
    if not isinstance(middle_payload, dict):
        return
    pdf_info = middle_payload.get("pdf_info")
    if not isinstance(pdf_info, list):
        return
    for position, page in enumerate(pdf_info):
        if not isinstance(page, dict):
            continue
        try:
            page_idx = int(page.get("page_idx", position))
        except (TypeError, ValueError):
            page_idx = position
        raw_size = page.get("page_size")
        page_size: Optional[Tuple[float, float]] = None
        if isinstance(raw_size, (list, tuple)) and len(raw_size) >= 2:
            try:
                width, height = float(raw_size[0]), float(raw_size[1])
                if width > 0 and height > 0:
                    page_size = (width, height)
            except (TypeError, ValueError):
                page_size = None
        if page_size is None and page_size_map:
            page_size = page_size_map.get(page_idx)
        yield page_idx, page, page_size


def _middle_candidates_by_page(
    middle_payload: Any,
    block_field: str,
    page_size_map: Optional[Dict[int, Tuple[float, float]]],
) -> Dict[int, List[Dict[str, Any]]]:
    result: Dict[int, List[Dict[str, Any]]] = {}
    for page_idx, page, page_size in _iter_middle_pages(middle_payload, page_size_map):
        entries: List[Dict[str, Any]] = []
        for block in page.get(block_field) or []:
            if not isinstance(block, dict) or _block_type(block) != "table":
                continue
            entries.append({
                "html": _best_nested_table_html(block),
                "norm_bbox": _normalize_bbox(block.get("bbox"), page_size=page_size),
                "caption": _middle_table_caption(block),
            })
        if entries:
            result[page_idx] = entries
    return result


def _v1_candidates_by_page(raw_dir: Path) -> Dict[int, List[Dict[str, Any]]]:
    """Read legacy flat content_list.json as a fallback source only."""
    data = _read_json(raw_dir / "content_list.json")
    if not isinstance(data, list) or any(isinstance(item, list) for item in data):
        return {}
    result: Dict[int, List[Dict[str, Any]]] = {}
    for item in data:
        if not isinstance(item, dict) or _block_type(item) != "table":
            continue
        try:
            page_idx = int(item.get("page_idx") or 0)
        except (TypeError, ValueError):
            page_idx = 0
        caption_raw = item.get("table_caption")
        caption = " ".join(str(part) for part in caption_raw) if isinstance(caption_raw, list) else str(caption_raw or "")
        result.setdefault(page_idx, []).append({
            "html": _first_usable(item.get("table_body"), item.get("html"), item.get("table_html")),
            "norm_bbox": _normalize_bbox(item.get("bbox"), relative_to_1000=True),
            "caption": caption,
        })
    return result


def _match_page_tables(
    targets: List[Dict[str, Any]],
    candidates: List[Dict[str, Any]],
) -> Dict[int, Dict[str, Any]]:
    """Return target-index -> candidate; ordinal first, then conservative IoU/caption."""
    if not targets or not candidates:
        return {}
    if len(targets) == len(candidates):
        return {index: candidates[index] for index in range(len(targets))}
    scored: List[Tuple[float, int, int]] = []
    for target_index, target in enumerate(targets):
        target_caption = _norm_caption(target.get("caption"))
        for candidate_index, candidate in enumerate(candidates):
            iou = _bbox_iou(target.get("norm_bbox"), candidate.get("norm_bbox"))
            caption_equal = bool(
                target_caption
                and target_caption == _norm_caption(candidate.get("caption"))
            )
            score = (1.0 + iou) if caption_equal else iou
            if score >= 0.25 or caption_equal:
                scored.append((score, target_index, candidate_index))
    matched: Dict[int, Dict[str, Any]] = {}
    used_targets: set[int] = set()
    used_candidates: set[int] = set()
    for _score, target_index, candidate_index in sorted(scored, reverse=True):
        if target_index in used_targets or candidate_index in used_candidates:
            continue
        matched[target_index] = candidates[candidate_index]
        used_targets.add(target_index)
        used_candidates.add(candidate_index)
    return matched


def _apply_candidate_stage(
    targets_by_page: Dict[int, List[Dict[str, Any]]],
    candidates_by_page: Dict[int, List[Dict[str, Any]]],
    source: str,
) -> None:
    for page_idx, targets in targets_by_page.items():
        candidates = candidates_by_page.get(page_idx) or []
        if not candidates:
            continue
        missing_indexes = [index for index, target in enumerate(targets) if not target["html"]]
        if not missing_indexes:
            continue
        missing_targets = [targets[index] for index in missing_indexes]
        matched = _match_page_tables(missing_targets, candidates)
        for missing_index, candidate in matched.items():
            target = targets[missing_indexes[missing_index]]
            if not table_html_is_usable(candidate.get("html")):
                continue
            html = str(candidate["html"]).strip()
            target["html"] = html
            target["source"] = source
            target["recovered"] = True
            target["content"]["html"] = html


def _raw_markdown_tables(raw_dir: Path, extra_paths: Iterable[Path]) -> List[str]:
    paths: List[Path] = [raw_dir / "content.md", *extra_paths]
    seen: set[str] = set()
    best: List[str] = []
    for path in paths:
        try:
            key = str(path.resolve())
        except OSError:
            key = str(path)
        if key in seen or not path.is_file():
            continue
        seen.add(key)
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            continue
        tables = [match.group(0).strip() for match in _HTML_TABLE_RE.finditer(text)]
        usable = [html for html in tables if table_html_is_usable(html)]
        # raw 目录的 Markdown 有时只保留了主通道的非空表；结构化输出目录的
        # Markdown 可能是完整的。选择可识别表最多的一份，而不是遇到第一份
        # 非空文件就停止；数量相同时保留 raw 目录优先。
        if len(usable) > len(best):
            best = usable
    return best


def _assign_raw_markdown_tables(targets: List[Dict[str, Any]], raw_tables: List[str], source: str) -> None:
    """Fill still-missing targets from raw Markdown without guessing ambiguous rows.

    - One raw table per target: Markdown preserves document table order.
    - A subset/all-extras mix: remove raw tables already represented in the
      structured targets by parsed-cell fingerprint; if the remainder count is
      exactly the missing count, assign the remainder in document order.
    - Otherwise leave the targets unfilled for a later, page-aware fallback.
    """
    missing = [target for target in targets if not target["html"]]
    if not missing or not raw_tables:
        return
    assignments: List[Tuple[Dict[str, Any], str]] = []
    if len(raw_tables) == len(targets):
        assignments = [(targets[index], raw_tables[index]) for index in range(len(targets)) if not targets[index]["html"]]
    else:
        known_counts = Counter(_table_fingerprint(target["html"]) for target in targets if target["html"])
        remaining: List[str] = []
        for html in raw_tables:
            fingerprint = _table_fingerprint(html)
            if known_counts[fingerprint] > 0:
                known_counts[fingerprint] -= 1
            else:
                remaining.append(html)
        if len(remaining) == len(missing):
            assignments = list(zip(missing, remaining))
    for target, html in assignments:
        html = html.strip()
        target["html"] = html
        target["source"] = source
        target["recovered"] = True
        target["content"]["html"] = html


def recover_table_html_assets(
    parsed_blocks: List[List[Dict[str, Any]]],
    raw_dir: Path,
    middle_payload: Any,
    *,
    page_size_map: Optional[Dict[int, Tuple[float, float]]] = None,
    extra_markdown_paths: Iterable[Path] = (),
    primary_source: str = SOURCE_CONTENT_LIST_V2,
) -> Tuple[Dict[Tuple[int, int], Dict[str, Any]], Dict[str, Any]]:
    """Fill missing table HTML and return provenance per (page_idx, block_index).

    Priority is the primary content list (v2, or v1 when ``primary_source`` says
    the loader used legacy content_list.json) -> legacy fallback -> middle.para_blocks
    -> raw content.md -> middle.preproc_blocks.  ``preproc`` is deliberately late:
    in real hybrid-engine output it can contain a shortened pre-merge HTML
    variant even when a fuller table exists in structured/Markdown artifacts.
    """
    if primary_source not in {SOURCE_CONTENT_LIST_V1, SOURCE_CONTENT_LIST_V2}:
        raise ValueError(f"unsupported primary table source: {primary_source}")
    targets: List[Dict[str, Any]] = []
    targets_by_page: Dict[int, List[Dict[str, Any]]] = {}
    for page_idx, page_blocks in enumerate(parsed_blocks):
        if not isinstance(page_blocks, list):
            continue
        for block_index, block in enumerate(page_blocks):
            if not isinstance(block, dict) or _block_type(block) != "table":
                continue
            raw_content = block.get("content")
            if isinstance(raw_content, str):
                content: Dict[str, Any] = {"html": raw_content} if table_html_is_usable(raw_content) else {}
                block["content"] = content
            elif isinstance(raw_content, dict):
                content = raw_content
            else:
                content = {}
                block["content"] = content
            primary_html = _first_usable(
                content.get("html"), content.get("table_html"), content.get("table_body")
            )
            if primary_html:
                content["html"] = primary_html
            raw_bbox = block.get("bbox")
            finite_bbox = _finite_bbox(raw_bbox)
            page_size = (page_size_map or {}).get(page_idx)
            target_norm_bbox: Optional[Tuple[float, float, float, float]] = None
            if finite_bbox is not None:
                if max(finite_bbox) <= 1100.0:
                    target_norm_bbox = tuple(value / 1000.0 for value in finite_bbox)  # type: ignore[assignment]
                elif page_size:
                    target_norm_bbox = tuple(
                        finite_bbox[i] / page_size[i % 2] for i in range(4)
                    )  # type: ignore[assignment]
            caption_raw = content.get("table_caption")
            if isinstance(caption_raw, list):
                caption = " ".join("".join(_iter_span_texts(part)) for part in caption_raw)
            else:
                caption = str(caption_raw or "")
            target = {
                "page_idx": page_idx,
                "block_index": block_index,
                "block": block,
                "content": content,
                "html": primary_html,
                "source": primary_source if primary_html else None,
                "recovered": False,
                "norm_bbox": target_norm_bbox,
                "caption": caption,
            }
            targets.append(target)
            targets_by_page.setdefault(page_idx, []).append(target)

    # Page-aware recoverable sources. Only fill entries still missing after the
    # previous stage; usable v2 HTML is never overwritten.
    _apply_candidate_stage(targets_by_page, _v1_candidates_by_page(raw_dir), SOURCE_CONTENT_LIST_V1)
    _apply_candidate_stage(
        targets_by_page,
        _middle_candidates_by_page(middle_payload, "para_blocks", page_size_map),
        SOURCE_MIDDLE_PARA,
    )
    raw_tables = _raw_markdown_tables(raw_dir, extra_markdown_paths)
    _assign_raw_markdown_tables(targets, raw_tables, SOURCE_RAW_MARKDOWN)
    _apply_candidate_stage(
        targets_by_page,
        _middle_candidates_by_page(middle_payload, "preproc_blocks", page_size_map),
        SOURCE_MIDDLE_PREPROC,
    )
    # raw Markdown 是全局有序的，可能只保留了部分表（例如其余表只能从
    # preproc 按页恢复）。preproc 缩小待填集合后再试一次，仍须满足指纹去重
    # 后数量恰好相等，不为有歧义的映射猜页。
    _assign_raw_markdown_tables(targets, raw_tables, SOURCE_RAW_MARKDOWN)

    info_by_block: Dict[Tuple[int, int], Dict[str, Any]] = {}
    by_source: Dict[str, int] = {}
    recovered = 0
    unrecovered = 0
    for target in targets:
        key = (target["page_idx"], target["block_index"])
        source = target["source"]
        if source:
            html = str(target["html"]).strip()
            target["content"]["html"] = html
            by_source[source] = by_source.get(source, 0) + 1
            is_recovered = bool(target["recovered"])
            if is_recovered:
                recovered += 1
            info_by_block[key] = {
                "table_html_source": source,
                "table_html_recovered": is_recovered,
            }
        else:
            unrecovered += 1
            info_by_block[key] = {
                "table_html_source": None,
                "table_html_recovered": False,
            }
    stats = {
        "total_tables": len(targets),
        "recovered": recovered,
        "unrecovered": unrecovered,
        "by_source": by_source,
    }
    return info_by_block, stats


__all__ = [
    "SOURCE_CONTENT_LIST_V1",
    "SOURCE_CONTENT_LIST_V2",
    "SOURCE_MIDDLE_PARA",
    "SOURCE_MIDDLE_PREPROC",
    "SOURCE_RAW_MARKDOWN",
    "recover_table_html_assets",
    "table_html_is_usable",
]
