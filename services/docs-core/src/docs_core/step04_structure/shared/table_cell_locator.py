"""把规范表格的逻辑单元格定位回 PDF 页面坐标。

设计约束（2026-12-25 返工后）：

- 规范 ``table_html`` 是文字、行列表结构和页面展示的唯一真相源，本模块只补
  ``table_cells`` 的 ``bbox``，不重排表格、不返回 OCR HTML；
- 有文本层的页面优先用 PyMuPDF 的真实 PDF 表格几何，文本逐格对齐，不靠均匀
  切分猜坐标；
- 图片型页面可选用 PaddleOCR 的行级文本框做受约束的对齐。OCR 只给几何，文字
  仍取自规范单元格；只有整条识别线的词元全部属于唯一一个规范单元格时才采用
  其真实行盒（或多行行盒的并集）。跨格合并线、重复文本等无法唯一确认的情形
  保持 ``bbox=None``，绝不按字数切分线框或估算填充。
"""
from __future__ import annotations

import base64
import json
import logging
import math
import os
import re
import unicodedata
import urllib.error
import urllib.request
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import fitz

from docs_core.step04_structure.shared.table_cells import (
    TABLE_CELLS_CONFIDENCE_LOW,
    TABLE_CELLS_LAYOUT_UNUSABLE,
    TABLE_CELLS_SOURCE_UNPOSITIONED,
    enrich_graph_nodes_table_cells,
    parse_table_grid,
)

logger = logging.getLogger(__name__)

TABLE_CELLS_SOURCE_PDF = "pdf"
TABLE_CELLS_SOURCE_OCR = "ocr"
TABLE_CELLS_SOURCE_VECTOR = "vector"
TABLE_CELLS_LAYOUT_PARTIAL = "partial"

# 只有规范单元格的全部词元都被唯一归属的 OCR 行覆盖，才用这些真实行盒的并集。
# 覆盖不全时框只圈住半格文字（甚至只是碰巧唯一的短词），宁可留空也不交付
# 一个看似精确、实际不完整的单元格定位。
_OCR_LINE_MIN_COVERAGE = 1.0

_TRUTHY = {"1", "true", "yes", "on"}
_FALSY = {"", "0", "false", "no", "off"}


def _tokens(value: Any) -> List[str]:
    text = unicodedata.normalize("NFKC", str(value or "")).casefold()
    return re.findall(r"[a-z0-9]+", text)


def _compact(value: Any) -> str:
    """用于 OCR 文本等值核对的去空白/标点形式；仅查归属，不改展示内容。"""
    text = unicodedata.normalize("NFKC", str(value or "")).casefold()
    return re.sub(r"[^a-z0-9]+", "", text)


def _similarity(left: Sequence[str], right: Sequence[str]) -> float:
    if not left or not right:
        return 0.0
    common = Counter(left) & Counter(right)
    return 2.0 * sum(common.values()) / (len(left) + len(right))


def _union(boxes: Sequence[Sequence[float]]) -> List[float]:
    return [
        min(box[0] for box in boxes),
        min(box[1] for box in boxes),
        max(box[2] for box in boxes),
        max(box[3] for box in boxes),
    ]


def _is_box(value: Any) -> bool:
    return (
        isinstance(value, (list, tuple))
        and len(value) >= 4
        and all(isinstance(v, (int, float)) and math.isfinite(float(v)) for v in value[:4])
        and float(value[2]) > float(value[0])
        and float(value[3]) > float(value[1])
    )


# ---------------------------------------------------------------------------
# 有文本层：PyMuPDF 真实表格线 / 单元格几何
# ---------------------------------------------------------------------------


def _pdf_table_rows(table: Any) -> List[Dict[str, Any]]:
    """把 fitz Table 的行列结构归一化为 [[x0,y0,x1,y1], ...] 行列表。"""
    page = table.page
    width, height = float(page.rect.width), float(page.rect.height)
    if width <= 0 or height <= 0:
        return []
    try:
        extracted = table.extract()
    except Exception:
        return []
    rows: List[Dict[str, Any]] = []
    for row_index, row in enumerate(getattr(table, "rows", []) or []):
        cells: List[Dict[str, Any]] = []
        values = extracted[row_index] if row_index < len(extracted) else []
        for column_index, box in enumerate(getattr(row, "cells", []) or []):
            if box is None or len(box) < 4:
                continue
            text = str(values[column_index] or "") if column_index < len(values) else ""
            normalized = [
                max(0.0, min(1.0, float(box[0]) / width)),
                max(0.0, min(1.0, float(box[1]) / height)),
                max(0.0, min(1.0, float(box[2]) / width)),
                max(0.0, min(1.0, float(box[3]) / height)),
            ]
            if not _is_box(normalized):
                continue
            cells.append({"box": normalized, "text": text.strip(), "tokens": _tokens(text)})
        rows.append({
            "cells": cells,
            "tokens": [token for cell in cells for token in cell["tokens"]],
        })
    return rows


def _box_intersection(left: Sequence[float], right: Sequence[float]) -> float:
    width = min(left[2], right[2]) - max(left[0], right[0])
    height = min(left[3], right[3]) - max(left[1], right[1])
    return max(0.0, width) * max(0.0, height)


def _select_pdf_table(page: Any, node_bbox: Sequence[float]) -> Optional[Any]:
    """按面积覆盖选择与规范表节点对应的 fitz 表，不把相邻表错配进来。"""
    try:
        tables = list(page.find_tables().tables)
    except Exception:
        return None
    width, height = float(page.rect.width), float(page.rect.height)
    if not tables or width <= 0 or height <= 0:
        return None
    target_area = max(
        1e-9,
        (max(0.0, min(1.0, node_bbox[2]) - max(0.0, node_bbox[0])))
        * (max(0.0, min(1.0, node_bbox[3]) - max(0.0, node_bbox[1]))),
    )
    best: Optional[Any] = None
    best_score = 0.0
    for table in tables:
        raw_box = getattr(table, "bbox", None)
        if not raw_box or len(raw_box) < 4:
            continue
        normalized = [
            float(raw_box[0]) / width,
            float(raw_box[1]) / height,
            float(raw_box[2]) / width,
            float(raw_box[3]) / height,
        ]
        intersection = _box_intersection(node_bbox, normalized)
        if intersection <= 0:
            continue
        table_area = max(1e-9, (normalized[2] - normalized[0]) * (normalized[3] - normalized[1]))
        score = intersection / min(target_area, table_area)
        if score > best_score:
            best_score, best = score, table
    return best if best_score >= 0.25 else None


def _align_rows(
    canonical_rows: Sequence[Dict[str, Any]],
    pdf_rows: Sequence[Dict[str, Any]],
    *,
    max_merge: int = 8,
    threshold: float = 0.52,
    merge_penalty: float = 0.035,
) -> Tuple[Dict[int, Tuple[int, int, float]], float]:
    """单调 DP：允许规范表多出幽灵行，也允许一条语义行被 PDF 拆成多行。"""
    n, m = len(canonical_rows), len(pdf_rows)
    negative = -1e9
    dp = [[negative] * (m + 1) for _ in range(n + 1)]
    back: List[List[Any]] = [[None] * (m + 1) for _ in range(n + 1)]
    dp[0][0] = 0.0
    for i in range(n + 1):
        for j in range(m + 1):
            value = dp[i][j]
            if value <= negative / 2:
                continue
            if i < n and value > dp[i + 1][j]:
                dp[i + 1][j] = value
                back[i + 1][j] = ("skip_c", i, j, 0, 0.0)
            if j < m and value > dp[i][j + 1]:
                dp[i][j + 1] = value
                back[i][j + 1] = ("skip_p", i, j, 0, 0.0)
            if i >= n or not canonical_rows[i]["tokens"]:
                continue
            physical_tokens: List[str] = []
            for k in range(1, min(max_merge, m - j) + 1):
                physical_tokens += pdf_rows[j + k - 1]["tokens"]
                score = _similarity(canonical_rows[i]["tokens"], physical_tokens)
                if score < threshold:
                    continue
                gain = score - merge_penalty * (k - 1)
                if value + gain > dp[i + 1][j + k]:
                    dp[i + 1][j + k] = value + gain
                    back[i + 1][j + k] = ("match", i, j, k, score)
    i, j = n, m
    matches: Dict[int, Tuple[int, int, float]] = {}
    while i or j:
        step = back[i][j]
        if step is None:
            break
        kind, previous_i, previous_j, take, score = step
        if kind == "match":
            matches[previous_i] = (previous_j, take, float(score))
        i, j = previous_i, previous_j
    return matches, float(dp[n][m])


def _align_cells(
    canonical_cells: Sequence[Dict[str, Any]],
    pdf_cells: Sequence[Dict[str, Any]],
    *,
    threshold: float = 0.48,
    merge_penalty: float = 0.025,
    max_merge: int = 8,
) -> Tuple[Dict[int, List[int]], Dict[int, float]]:
    """同一规范行内的非空单元格单调对齐，允许 fitz 把一格文字拆成多格。"""
    n, m = len(canonical_cells), len(pdf_cells)
    negative = -1e9
    dp = [[negative] * (m + 1) for _ in range(n + 1)]
    back: List[List[Any]] = [[None] * (m + 1) for _ in range(n + 1)]
    dp[0][0] = 0.0
    for i in range(n + 1):
        for j in range(m + 1):
            value = dp[i][j]
            if value <= negative / 2:
                continue
            if i < n and value > dp[i + 1][j]:
                dp[i + 1][j] = value
                back[i + 1][j] = ("skip_c", i, j, 0, 0.0)
            if j < m and value > dp[i][j + 1]:
                dp[i][j + 1] = value
                back[i][j + 1] = ("skip_p", i, j, 0, 0.0)
            if i >= n:
                continue
            physical_tokens: List[str] = []
            for k in range(1, min(max_merge, m - j) + 1):
                physical_tokens += pdf_cells[j + k - 1]["tokens"]
                score = _similarity(canonical_cells[i]["tokens"], physical_tokens)
                if score < threshold:
                    continue
                gain = score - merge_penalty * (k - 1)
                if value + gain > dp[i + 1][j + k]:
                    dp[i + 1][j + k] = value + gain
                    back[i + 1][j + k] = ("match", i, j, k, score)
    i, j = n, m
    mapping: Dict[int, List[int]] = {}
    scores: Dict[int, float] = {}
    while i or j:
        step = back[i][j]
        if step is None:
            break
        kind, previous_i, previous_j, take, score = step
        if kind == "match":
            mapping[previous_i] = list(range(previous_j, previous_j + take))
            scores[previous_i] = float(score)
        i, j = previous_i, previous_j
    return mapping, scores


def _locate_pdf_word_residuals(
    words: Sequence[Sequence[Any]],
    *,
    page_width: float,
    page_height: float,
    canonical_cells: Sequence[Dict[str, Any]],
    occupied_boxes: Sequence[Sequence[float]],
    positioned_keys: Sequence[Tuple[int, int]] = (),
) -> Dict[Tuple[int, int], Dict[str, Any]]:
    """从 PyMuPDF 真实单词盒找回同一物理格里被拆成多个逻辑格的小标题。

    少数数字页的规范表会把一个纵向合并物理格里的多段小标题拆成独立规范格，
    ``fitz.Table.extract`` 却只给整块一个大盒。这里仅在所选物理表内，用连续的
    PDF 单词序列精确匹配尚未定位的规范格文字；候选框必须完全在页内、不得与
    已交付的格框重叠，并且未占用位置只能出现一次。否则宁可留空，不用近似列
    宽或字符比例切片。
    """
    if not words or page_width <= 0 or page_height <= 0:
        return {}
    tokens: List[str] = []
    token_boxes: List[List[float]] = []
    for word in words:
        if len(word) < 5:
            continue
        for token in _tokens(word[4]):
            tokens.append(token)
            token_boxes.append([float(word[0]), float(word[1]), float(word[2]), float(word[3])])
    if not tokens:
        return {}
    occupied = [list(box[:4]) for box in occupied_boxes if _is_box(box)]
    already_positioned = set(positioned_keys)
    residuals: Dict[Tuple[int, int], Dict[str, Any]] = {}
    for cell in sorted(canonical_cells, key=lambda item: (int(item["row"]), int(item["col"]))):
        key = (int(cell["row"]), int(cell["col"]))
        if key in already_positioned or key in residuals:
            continue
        needle = _tokens(cell.get("text", ""))
        if not needle or len(needle) > len(tokens):
            continue
        candidates: List[List[float]] = []
        for start in range(0, len(tokens) - len(needle) + 1):
            if tokens[start:start + len(needle)] != needle:
                continue
            used = token_boxes[start:start + len(needle)]
            raw = [
                min(box[0] for box in used) / page_width,
                min(box[1] for box in used) / page_height,
                max(box[2] for box in used) / page_width,
                max(box[3] for box in used) / page_height,
            ]
            if not _is_box(raw) or any(value < 0.0 or value > 1.0 for value in raw):
                continue
            if any(_box_intersection(raw, box) > 1e-10 for box in occupied):
                continue
            candidates.append([round(value, 6) for value in raw])
        if len(candidates) != 1:
            continue
        box = candidates[0]
        residuals[key] = {"bbox": box, "score": 1.0, "method": "pdf_word_run"}
        occupied.append(box)
    return residuals


def _locate_digital_table(
    page: Any,
    node: Dict[str, Any],
    grid: Dict[str, Any],
    *,
    row_start: int = 0,
    row_end: Optional[int] = None,
    meta: Optional[Dict[str, Any]] = None,
) -> Dict[Tuple[int, int], Dict[str, Any]]:
    """返回 {(row,col): {bbox,score,method}}；没有把握的行列不返回。"""
    node_bbox = node.get("bbox")
    if not _is_box(node_bbox):
        return {}
    table = _select_pdf_table(page, [float(v) for v in node_bbox[:4]])
    if table is None:
        return {}
    pdf_rows = _pdf_table_rows(table)
    if not pdf_rows:
        return {}
    rows_count = int(grid["rows_count"])
    start = max(0, int(row_start))
    stop = rows_count if row_end is None else min(rows_count, max(start, int(row_end)))
    canonical_rows: List[Dict[str, Any]] = []
    for row_index in range(start, stop):
        row_cells = [cell for cell in grid["cells"] if int(cell["row"]) == row_index]
        canonical_rows.append({
            "row": row_index,
            "cells": row_cells,
            # rowspan 的文字只在其起始行参与一次，避免重复消耗真实行。
            "tokens": [
                token
                for cell in row_cells
                if cell.get("text", "").strip()
                for token in _tokens(cell["text"])
            ],
        })
    matches, _ = _align_rows(canonical_rows, pdf_rows)
    if meta is not None:
        meta["matched_rows"] = len(matches)
        meta["row_limit"] = (
            int(canonical_rows[max(matches)]["row"]) + 1 if matches else start
        )
    located: Dict[Tuple[int, int], Dict[str, Any]] = {}
    for row_index, (pdf_start, pdf_take, row_score) in matches.items():
        row_cells = canonical_rows[row_index]["cells"]
        nonempty = [
            dict(cell, tokens=_tokens(cell["text"]))
            for cell in row_cells
            if cell.get("text", "").strip() and _tokens(cell["text"])
        ]
        if not nonempty:
            continue
        physical: List[Dict[str, Any]] = []
        for physical_row in pdf_rows[pdf_start:pdf_start + pdf_take]:
            physical.extend(
                cell for cell in physical_row["cells"]
                if cell["text"].strip() and cell["tokens"]
            )
        mapping, scores = _align_cells(nonempty, physical)
        for cell_index, physical_indices in mapping.items():
            cell = nonempty[cell_index]
            box = _union([
                physical[index]["box"]
                for index in physical_indices
                if 0 <= index < len(physical)
            ])
            if not _is_box(box):
                continue
            located[(int(cell["row"]), int(cell["col"]))] = {
                "bbox": [round(float(v), 6) for v in box],
                "score": round(float(scores.get(cell_index, row_score)), 3),
                "method": "pdf_table_cell",
            }
    # 规范表偶把同一合并物理格里的多段小标题拆成独立逻辑格；只有精确且未占用
    # 的 PDF 单词序列才可补回，普通“重复文本/幽灵行”不会进入此分支。
    table_box = getattr(table, "bbox", None)
    if table_box and len(table_box) >= 4 and located:
        left, top, right, bottom = [float(value) for value in table_box[:4]]
        table_words = [
            word for word in page.get_text("words")
            if len(word) >= 5
            and left <= (float(word[0]) + float(word[2])) / 2 <= right
            and top <= (float(word[1]) + float(word[3])) / 2 <= bottom
        ]
        located.update(_locate_pdf_word_residuals(
            table_words,
            page_width=float(page.rect.width),
            page_height=float(page.rect.height),
            canonical_cells=[
                cell for cell in grid["cells"] if start <= int(cell["row"]) < stop
            ],
            occupied_boxes=[hit["bbox"] for hit in located.values()],
            positioned_keys=list(located),
        ))
    return located


# ---------------------------------------------------------------------------
# 图片型页面：PaddleOCR 行盒（只负责坐标）
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TableCellOcrConfig:
    enabled: bool = True
    base_url: str = "http://127.0.0.1:8302"
    timeout_seconds: float = 600.0

    @classmethod
    def from_env(cls, env: Optional[Dict[str, str]] = None) -> "TableCellOcrConfig":
        source = os.environ if env is None else env
        raw_enabled = str(source.get("DOCS_TABLE_OCR_ENABLED", "")).strip().lower()
        if raw_enabled not in _TRUTHY | _FALSY:
            logger.warning("未识别的 DOCS_TABLE_OCR_ENABLED=%r，按默认开启处理", raw_enabled)
        try:
            timeout = float(source.get("DOCS_TABLE_OCR_TIMEOUT", "600"))
            if not math.isfinite(timeout) or timeout <= 0:
                raise ValueError
        except (TypeError, ValueError):
            timeout = 600.0
        return cls(
            # 转曲 PDF 的表格定位是产品的默认能力，不要求调用方知道 OCR 特参。
            # 仅显式配置 false/0/no/off 时关闭，供没有 OCR 服务或排障时受控降级。
            enabled=raw_enabled not in {"0", "false", "no", "off"},
            base_url=str(source.get("DOCS_TABLE_OCR_URL", "http://127.0.0.1:8302")).strip()
            or "http://127.0.0.1:8302",
            timeout_seconds=timeout,
        )


class PaddleCellOcr:
    """按页取 PaddleOCR 行盒；默认开启，输入只在本机配置的服务处理。"""

    def __init__(self, config: TableCellOcrConfig, *, cache_dir: Optional[Path] = None) -> None:
        self.config = config
        self.cache_dir = Path(cache_dir) if cache_dir else None
        self._memory: Dict[Tuple[str, int], List[Dict[str, Any]]] = {}

    @classmethod
    def from_env(cls, env: Optional[Dict[str, str]] = None) -> "PaddleCellOcr":
        return cls(TableCellOcrConfig.from_env(env))

    def lines_for_page(self, document: Any, pdf_path: Path, page_idx: int) -> Optional[List[Dict[str, Any]]]:
        if not self.config.enabled:
            return None
        key = (str(pdf_path), int(page_idx))
        if key in self._memory:
            return self._memory[key]
        cache_file = self.cache_dir / f"p{page_idx}.json" if self.cache_dir else None
        lines: Optional[List[Dict[str, Any]]] = None
        if cache_file and cache_file.exists():
            try:
                lines = normalize_ocr_lines(json.loads(cache_file.read_text(encoding="utf-8")), page_idx=int(page_idx))
            except Exception as exc:  # 坏缓存按未命中处理，重新请求服务。
                logger.warning("忽略无法读取的表格单元格 OCR 缓存 %s: %s", cache_file, exc)
        if lines is None:
            one = fitz.open()
            try:
                one.insert_pdf(document, from_page=int(page_idx), to_page=int(page_idx))
                pdf_bytes = one.tobytes()
            finally:
                one.close()
            payload = self._post_page(pdf_bytes)
            lines = normalize_ocr_lines(payload, page_idx=int(page_idx))
            if cache_file:
                try:
                    cache_file.parent.mkdir(parents=True, exist_ok=True)
                    cache_file.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
                except OSError as exc:
                    logger.warning("写入表格单元格 OCR 缓存失败 %s: %s", cache_file, exc)
        self._memory[key] = lines
        return lines

    def _post_page(self, pdf_bytes: bytes) -> Dict[str, Any]:
        url = self.config.base_url.rstrip("/") + "/layout-parsing"
        body = {
            "file": base64.b64encode(pdf_bytes).decode("ascii"),
            "fileType": 0,
            # 关闭会重排/扭转页面的预处理。这里的坐标必须对应原始 PDF 页，
            # 否则模型看到的“校正后页面”无法与该页的规范表/PDF 高亮对齐。
            "useDocOrientationClassify": False,
            "useDocUnwarping": False,
            "useTextlineOrientation": False,
            "useTableRecognition": True,
            "useFormulaRecognition": True,
            "useChartRecognition": False,
            "useSealRecognition": False,
            "visualize": False,
            "returnMarkdownImages": False,
        }
        request = urllib.request.Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.config.timeout_seconds) as response:
                raw = response.read()
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise RuntimeError(f"无法访问 OCR 服务 {url}: {exc}") from exc
        return json.loads(raw)


def normalize_ocr_lines(payload: Dict[str, Any], *, page_idx: int) -> List[Dict[str, Any]]:
    """把 /layout-parsing 的单页返回压成排序后的行文本框（页面归一化坐标）。"""
    del page_idx  # 由调用方按页隔离；保留参数让测试明确语义。
    if payload.get("errorCode") not in (0, None):
        raise ValueError(str(payload.get("errorMsg") or "PaddleOCR 返回错误"))
    results = ((payload.get("result") or {}).get("layoutParsingResults") or [])
    if not results:
        raise ValueError("PaddleOCR 返回没有 layoutParsingResults")
    pruned = results[0].get("prunedResult") or {}
    width, height = float(pruned.get("width") or 0), float(pruned.get("height") or 0)
    if width <= 0 or height <= 0:
        raise ValueError("PaddleOCR 返回缺少页面宽高")
    ocr = pruned.get("overall_ocr_res") or {}
    texts = ocr.get("rec_texts") or []
    boxes = ocr.get("rec_boxes") or []
    lines: List[Dict[str, Any]] = []
    for index, (text, box) in enumerate(zip(texts, boxes)):
        if not _is_box(box):
            continue
        clean = str(text or "").strip()
        if not clean:
            continue
        normalized = [
            max(0.0, min(1.0, float(box[0]) / width)),
            max(0.0, min(1.0, float(box[1]) / height)),
            max(0.0, min(1.0, float(box[2]) / width)),
            max(0.0, min(1.0, float(box[3]) / height)),
        ]
        lines.append({"idx": index, "text": clean, "box": normalized, "tokens": _tokens(clean)})
    lines.sort(key=lambda line: (line["box"][1], line["box"][0], line["idx"]))
    return lines


def _ocr_lines_for_node(
    page_lines: Sequence[Dict[str, Any]],
    peers: Sequence[Dict[str, Any]],
    node: Dict[str, Any],
) -> List[Dict[str, Any]]:
    if not page_lines:
        return []
    if len(peers) == 1:
        low = float(node["bbox"][1]) - 0.03
        high = float(node["bbox"][3]) + 0.03
        return [
            line for line in page_lines
            if low <= (line["box"][1] + line["box"][3]) / 2 <= high
        ]
    # 同页多张规范表（例如 p36 的 8 张表单）：每个行盒只归最近的一张。
    def distance(peer: Dict[str, Any], line: Dict[str, Any]) -> float:
        box, candidate = line["box"], peer["bbox"]
        x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        dx = max(float(candidate[0]) - x, 0.0, x - float(candidate[2]))
        dy = max(float(candidate[1]) - y, 0.0, y - float(candidate[3]))
        return dx * dx + dy * dy
    return [line for line in page_lines if min(peers, key=lambda peer: distance(peer, line)) is node]


def _align_ocr_rows(
    canonical_rows: Sequence[Dict[str, Any]],
    lines: Sequence[Dict[str, Any]],
    *,
    threshold: float = 0.55,
    merge_penalty: float = 0.015,
    max_take: int = 16,
) -> Tuple[Dict[int, Tuple[int, int, float]], float]:
    n, m = len(canonical_rows), len(lines)
    negative = -1e9
    dp = [[negative] * (m + 1) for _ in range(n + 1)]
    back: List[List[Any]] = [[None] * (m + 1) for _ in range(n + 1)]
    dp[0][0] = 0.0
    for i in range(n + 1):
        for j in range(m + 1):
            value = dp[i][j]
            if value <= negative / 2:
                continue
            if i < n and value > dp[i + 1][j]:
                dp[i + 1][j] = value
                back[i + 1][j] = ("skip_c", i, j, 0, 0.0)
            if j < m and value > dp[i][j + 1]:
                dp[i][j + 1] = value
                back[i][j + 1] = ("skip_l", i, j, 0, 0.0)
            if i >= n or not canonical_rows[i]["tokens"]:
                continue
            line_tokens: List[str] = []
            for k in range(1, min(max_take, m - j) + 1):
                line_tokens += lines[j + k - 1]["tokens"]
                if not line_tokens:
                    continue
                score = _similarity(canonical_rows[i]["tokens"], line_tokens)
                if score < threshold:
                    continue
                gain = score - merge_penalty * (k - 1)
                if value + gain > dp[i + 1][j + k]:
                    dp[i + 1][j + k] = value + gain
                    back[i + 1][j + k] = ("match", i, j, k, score)
    i, j = n, m
    matches: Dict[int, Tuple[int, int, float]] = {}
    while i or j:
        step = back[i][j]
        if step is None:
            break
        kind, previous_i, previous_j, take, score = step
        if kind == "match":
            matches[previous_i] = (previous_j, take, float(score))
        i, j = previous_i, previous_j
    return matches, float(dp[n][m])


def _distribute_ocr_lines(
    row_cells: Sequence[Dict[str, Any]],
    assigned_lines: Sequence[Dict[str, Any]],
    node: Dict[str, Any],
    grid: Dict[str, Any],
) -> Dict[int, Tuple[List[float], str, float]]:
    """仅用完整且归属唯一的 OCR 行盒覆盖规范单元格。

    OCR 行可能横跨多个规范格，也可能出现多个相同的 ``NA``。对这两种情况
    没有真实的字/词级边界可用，不能按字符比例或近似列位置切分线框。这里的
    文本相等核对忽略空白和标点：``01-Apr-2026 04:00 PM`` 与
    ``01-Apr-202604:00PM`` 是同一串字符。只接受识别线的全部字符可归属到规范
    格、且所有归属线的真实框并集字符数/频次恰好覆盖该格；一个单元格占多条
    OCR 行时，只合并确实归属于它的真实行盒。跨两格的合并线不切分、不盗用。
    """
    del node, grid
    if not assigned_lines:
        return {}
    if len(row_cells) == 1:
        return {0: (_union([line["box"] for line in assigned_lines]), "ocr_row", 1.0)}
    cell_texts = [_compact(cell["text"]) for cell in row_cells]
    cell_counts = [Counter(text) for text in cell_texts]
    owners: Dict[int, List[Dict[str, Any]]] = {}
    matched_counts: Dict[int, Counter] = {}
    repeated: Dict[Tuple[str, Tuple[int, ...]], List[Dict[str, Any]]] = {}
    for line in assigned_lines:
        line_text = _compact(line["text"])
        if not line_text:
            continue
        line_counts = Counter(line_text)
        exact = [index for index, text in enumerate(cell_texts) if text == line_text]
        if len(exact) > 1:
            # 同一行里完全相同的重复值（典型是多个 NA）。当识别到的重复行数
            # 与完全相同值的规范格数相等时，左右位置顺序是可由真实框确定的：
            # OCR 行从左到右只能依次对应规范行中从左到右的相同值格。
            # 少识别一条就不配对，避免猜它属于哪个格。
            signature = (line_text, tuple(exact))
            repeated.setdefault(signature, []).append(line)
            continue
        if len(exact) == 1:
            candidates = exact
        else:
            # 一条较长规范格的片段（如换行后的继续行）。先只接受唯一包含它的
            # 规范格；最终仍须由多条真实行盒完整覆盖整个格，短词偶遇不会成框。
            candidates = [
                index
                for index, available in enumerate(cell_counts)
                if available and line_text in cell_texts[index]
            ]
        if len(candidates) != 1:
            continue
        owner = candidates[0]
        owners.setdefault(owner, []).append(line)
        matched_counts[owner] = matched_counts.get(owner, Counter()) + line_counts
    for (line_text, candidates), repeated_lines in repeated.items():
        if len(candidates) != len(repeated_lines):
            continue
        if any(cell_texts[index] != line_text for index in candidates):
            continue
        ordered_lines = sorted(repeated_lines, key=lambda line: (line["box"][0], line["box"][1]))
        for owner, line in zip(candidates, ordered_lines):
            owners.setdefault(owner, []).append(line)
            matched_counts[owner] = matched_counts.get(owner, Counter()) + Counter(line_text)
    result: Dict[int, Tuple[List[float], str, float]] = {}
    for index, owned_lines in owners.items():
        total = len(cell_texts[index])
        if total <= 0:
            continue
        coverage = sum(matched_counts[index].values()) / max(1, total)
        if coverage < _OCR_LINE_MIN_COVERAGE:
            continue
        result[index] = (
            _union([line["box"] for line in owned_lines]),
            "ocr_line",
            round(min(1.0, coverage), 3),
        )
    # PaddleOCR 偶尔会把一行文字识别正确，但 rec_box 横向跨进邻格（本样张
    # p16 row13 的发布时间框就覆盖了旁边 Corr.pdf 的大部分）。字符匹配本身
    # 无法发现这种几何冲突；当两个候选框重叠超过较小框的一半时，框已不能
    # 作为格级定位证据，宁可两格都留空，也不输出会亮到邻格的伪精确框。
    def box_area(box: Sequence[float]) -> float:
        return max(0.0, float(box[2]) - float(box[0])) * max(0.0, float(box[3]) - float(box[1]))

    conflicting: set[int] = set()
    indices = sorted(result)
    for left_at, left in enumerate(indices):
        left_box = result[left][0]
        left_area = box_area(left_box)
        for right in indices[left_at + 1:]:
            right_box = result[right][0]
            overlap = box_area([
                max(float(left_box[0]), float(right_box[0])),
                max(float(left_box[1]), float(right_box[1])),
                min(float(left_box[2]), float(right_box[2])),
                min(float(left_box[3]), float(right_box[3])),
            ])
            smaller = min(left_area, box_area(right_box))
            if smaller > 0.0 and overlap / smaller > 0.5:
                conflicting.update((left, right))
    for index in conflicting:
        result.pop(index, None)
    return result


def _locate_ocr_table(
    node: Dict[str, Any],
    grid: Dict[str, Any],
    lines: Sequence[Dict[str, Any]],
    *,
    row_start: int = 0,
    row_end: Optional[int] = None,
) -> Dict[Tuple[int, int], Dict[str, Any]]:
    row_numbers = [
        row_index
        for row_index in range(int(grid["rows_count"]))
        if row_index >= row_start and (row_end is None or row_index < row_end)
    ]
    canonical_rows: List[Dict[str, Any]] = []
    for row_index in row_numbers:
        row_cells = [cell for cell in grid["cells"] if int(cell["row"]) == row_index]
        canonical_rows.append({
            "cells": row_cells,
            "tokens": [
                token
                for cell in row_cells
                if cell.get("text", "").strip()
                for token in _tokens(cell["text"])
            ],
        })
    matches, _ = _align_ocr_rows(canonical_rows, lines)
    located: Dict[Tuple[int, int], Dict[str, Any]] = {}
    for local_row_index, (line_start, line_take, row_score) in matches.items():
        row_index = row_numbers[local_row_index]
        nonempty = [cell for cell in canonical_rows[local_row_index]["cells"] if cell.get("text", "").strip()]
        if not nonempty:
            continue
        prepared = [dict(cell, tokens=_tokens(cell["text"])) for cell in nonempty]
        assigned = list(lines[line_start:line_start + line_take])
        distribution = _distribute_ocr_lines(prepared, assigned, node, grid)
        for index, (box, method, confidence) in distribution.items():
            cell = nonempty[index]
            if not _is_box(box):
                continue
            position_confidence = row_score if method == "ocr_row" else confidence
            located[(int(cell["row"]), int(cell["col"]))] = {
                "bbox": [round(float(v), 6) for v in box],
                "score": round(float(row_score), 3),
                "confidence": round(float(position_confidence), 3),
                "method": method,
            }
    return located


# ---------------------------------------------------------------------------
# 转曲矢量页：先恢复物理线框，再关联逻辑格
# ---------------------------------------------------------------------------


def _vector_raster_rule_rects(page: Any) -> List[List[float]]:
    """从页面实际渲染出的横竖规则线恢复真实闭合格。

    部分转曲 PDF 的 ``get_drawings()`` 只保留单元格边框的若干条，单靠这些
    填充条做连通域会把左边的开放区域整个漏掉。渲染后的页面仍包含完整的
    视觉规则线：用长横/长竖核只保留直线，再在补集上取被规则线围住的区域。
    得到的仍是页面实际画出的闭合框，不做按文字长度估算，也不会补画缺失线。
    """
    try:
        import cv2  # type: ignore
        import numpy as np  # type: ignore
    except Exception:
        return []
    try:
        page_rect = page.rect
        width_pt, height_pt = float(page_rect.width), float(page_rect.height)
        if not (20 <= width_pt <= 10000 and 20 <= height_pt <= 10000):
            return []
        scale = 4
        pixmap = page.get_pixmap(
            matrix=fitz.Matrix(scale, scale), colorspace=fitz.csGRAY, alpha=False,
        )
        gray = np.frombuffer(pixmap.samples, dtype=np.uint8).reshape(pixmap.height, pixmap.width)
        # 120dpi 渲染下文字笔画短，表格横竖线贯穿至少一个单元格（12pt / 6pt）。
        binary = (gray < 225).astype(np.uint8) * 255
        horizontal = cv2.morphologyEx(
            binary, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (48, 1)),
        )
        vertical = cv2.morphologyEx(
            binary, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, 24)),
        )
        # 抗锯齿线交点在亚像素处可能留一两个像素的缝；微膨胀只闭合交点，
        # 不延长线段，不连接本来没有规则线的地方。
        rules = cv2.dilate(cv2.bitwise_or(horizontal, vertical), np.ones((3, 3), np.uint8))
        count, _, stats, _ = cv2.connectedComponentsWithStats((rules == 0).astype(np.uint8), 4)
        candidates: List[List[int]] = []
        for index in range(1, count):
            x, y, width, height, area = map(int, stats[index])
            if (
                area < 1200
                or x <= 0
                or y <= 0
                or x + width >= pixmap.width
                or y + height >= pixmap.height
                or width < 55
                or height < 20
            ):
                continue
            candidates.append([x, y, width, height])
        result: List[List[float]] = []
        for x, y, width, height in candidates:
            # 表格外的大白底与格内区域隔着规则线，不会被连通域合在一起；
            # 同一边框的厚度可能产生包住内格的“回”形窄缝，只留更内层的格。
            if any(
                bx >= x and by >= y and bx + bw <= x + width and by + bh <= y + height
                and bw < width and bh < height
                for bx, by, bw, bh in candidates
                if (bx, by, bw, bh) != (x, y, width, height)
            ):
                continue
            result.append([
                round(x / pixmap.width, 6),
                round(y / pixmap.height, 6),
                round((x + width) / pixmap.width, 6),
                round((y + height) / pixmap.height, 6),
            ])
        return sorted(result, key=lambda rect: (rect[1], rect[0]))
    except Exception as exc:
        logger.debug("转曲页规则线栅格恢复失败: %s", exc)
        return []


def _vector_rule_rects(page: Any) -> List[List[float]]:
    """从 fill-only 矢量轮廓的细长填充条恢复闭合的物理单元格。

    返回的是不含边框线的单元格**内容区域**，单位为页面 point。
    这是 PDF 绘制的真实规则线所形成的闭合区域，不是按文字长度估算的框。
    仅接受轴对齐的细长规则条；没有 OpenCV/numpy 时明确降级为空列表。
    """
    raster_rects = _vector_raster_rule_rects(page)
    if raster_rects:
        return raster_rects
    try:
        import cv2  # type: ignore
        import numpy as np  # type: ignore
    except Exception:
        return []
    try:
        page_rect = page.rect
        width_pt, height_pt = float(page_rect.width), float(page_rect.height)
        if not (20 <= width_pt <= 10000 and 20 <= height_pt <= 10000):
            return []
        scale = 4
        width = int(round(width_pt * scale))
        height = int(round(height_pt * scale))
        mask = np.zeros((height, width), np.uint8)
        rule_count = 0
        for drawing in page.get_drawings():
            rect = drawing.get("rect")
            if rect is None or not isinstance(rect, (fitz.Rect,)):
                continue
            if (rect.height <= 2.2 and rect.width >= 12) or (rect.width <= 2.2 and rect.height >= 7):
                cv2.rectangle(
                    mask,
                    (int(rect.x0 * scale), int(rect.y0 * scale)),
                    (int(rect.x1 * scale), int(rect.y1 * scale)),
                    255,
                    -1,
                )
                rule_count += 1
        if rule_count < 8:
            return []
        count, _, stats, _ = cv2.connectedComponentsWithStats((mask == 0).astype(np.uint8), 4)
        candidates: List[List[int]] = []
        for index in range(1, count):
            x, y, w, h, area = map(int, stats[index])
            if (
                area < 5000
                or x <= 0
                or y <= 0
                or x + w >= width
                or y + h >= height
                or w < 80
                or h < 30
            ):
                continue
            candidates.append([x, y, w, h])
        # 同一条线宽会产生包住真实单元格的“回”字形窄缝区域，剔除包含更小区域的容器。
        result: List[List[float]] = []
        for x, y, w, h in candidates:
            if any(
                bx >= x and by >= y and bx + bw <= x + w and by + bh <= y + h and bw < w and bh < h
                for bx, by, bw, bh in candidates
                if (bx, by, bw, bh) != (x, y, w, h)
            ):
                continue
            result.append([
                x / scale / width_pt,
                y / scale / height_pt,
                (x + w) / scale / width_pt,
                (y + h) / scale / height_pt,
            ])
        return result
    except Exception as exc:
        logger.debug("矢量表格线恢复失败: %s", exc)
        return []


def _vector_row_bands(
    rects: Sequence[Sequence[float]],
    lines: Sequence[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """把真实闭合格的矩形按同一水平基线归成物理行，并汇集落在这行的 OCR。

    一个物理行里既有 MinerU 拆成一格的整行（左上角 metadata 的标签和值），
    也有四列 Critical Dates 或五列的模板表。这里只恢复"物理行"这层结构，
    不把 OCR 横跨多个闭合格的行盒猜着切开。
    """
    ordered = sorted(
        (list(rect) for rect in rects if _is_box(rect)),
        key=lambda rect: (float(rect[1]), float(rect[0])),
    )
    bands: List[Dict[str, Any]] = []
    for rect in ordered:
        centre = (float(rect[1]) + float(rect[3])) / 2
        height = float(rect[3]) - float(rect[1])
        band = next(
            (
                item for item in bands
                if abs(centre - item["centre"]) <= max(0.003, min(height, item["height"]) * 0.25)
            ),
            None,
        )
        if band is None:
            bands.append({
                "boxes": [rect],
                "y0": float(rect[1]),
                "y1": float(rect[3]),
                "centre": centre,
                "height": height,
            })
            continue
        band["boxes"].append(rect)
        band["y0"] = min(band["y0"], float(rect[1]))
        band["y1"] = max(band["y1"], float(rect[3]))
        band["centre"] = (band["y0"] + band["y1"]) / 2
        band["height"] = band["y1"] - band["y0"]

    for band in bands:
        boxes = sorted(band["boxes"], key=lambda rect: (float(rect[0]), float(rect[1])))
        band["boxes"] = boxes
        x0, x1 = min(float(box[0]) for box in boxes), max(float(box[2]) for box in boxes)
        pad = max(0.0015, min(0.0035, (band["y1"] - band["y0"]) * 0.22))
        belongs: List[Tuple[float, float, int, str]] = []
        for line_index, line in enumerate(lines):
            box = line.get("box") or line.get("bbox")
            if not _is_box(box):
                continue
            centre_x, centre_y = (float(box[0]) + float(box[2])) / 2, (float(box[1]) + float(box[3])) / 2
            if not (x0 - 0.002 <= centre_x <= x1 + 0.002):
                continue
            if not (band["y0"] - pad <= centre_y <= band["y1"] + pad):
                continue
            belongs.append((float(box[1]), float(box[0]), line_index, str(line.get("text") or "")))
        belongs.sort()
        band["lines"] = [lines[item[2]] for item in belongs]
        band["tokens"] = [
            token for line in band["lines"] for token in _tokens(line.get("text"))
        ]
    return bands


def _anchor_vector_rects(
    rects: Sequence[Sequence[float]],
    anchors: Optional[Dict[Tuple[int, int], Dict[str, Any]]],
    *,
    tolerance: float = 0.004,
) -> Dict[Tuple[int, int], List[float]]:
    """把已由完整 OCR 行证明的锚点格吸附到包含它的真实闭合格。

    并排子表可能有不同的行基线，同一个规范行会同时使用左右两个物理带；
    此时不能把一条物理带里的矩形按序号硬套给整条规范行。OCR 锚点已经由
    整行文字和完整字频独立证明，可用来确定它实际所在的闭合格。
    """
    matched: Dict[Tuple[int, int], List[float]] = {}
    claims: Dict[Tuple[float, ...], List[Tuple[int, int]]] = {}
    if not anchors:
        return matched
    ordered = [list(rect) for rect in rects if _is_box(rect)]
    for key, anchor in anchors.items():
        anchor_box = anchor.get("bbox") if isinstance(anchor, dict) else None
        if not _is_box(anchor_box):
            continue
        x = (float(anchor_box[0]) + float(anchor_box[2])) / 2
        y = (float(anchor_box[1]) + float(anchor_box[3])) / 2
        containing = [
            rect for rect in ordered
            if float(rect[0]) - tolerance <= x <= float(rect[2]) + tolerance
            and float(rect[1]) - tolerance <= y <= float(rect[3]) + tolerance
        ]
        if not containing:
            continue
        # 正常闭合格互不包含；万一出现嵌套，取面积最小的那个。
        chosen = min(
            containing,
            key=lambda rect: (float(rect[2]) - float(rect[0])) * (float(rect[3]) - float(rect[1])),
        )
        matched[key] = chosen
        claims.setdefault(tuple(float(value) for value in chosen), []).append(key)
    # 闭合线检测偶尔会漏掉一条内部竖线，把相邻两格合并成一个大矩形。
    # 多个独立 OCR 锚点同时落在同一个矩形里时无法判断它究竟对应哪一格；
    # 此时不能给每个锚点都写上同一个框（既重复又一错一），退回各自的
    # 真实 OCR 行盒，让候选矩形保持未分配。
    ambiguous = {tuple(float(value) for value in rect) for rect, owners in claims.items() if len(owners) > 1}
    return {
        key: rect for key, rect in matched.items()
        if tuple(float(value) for value in rect) not in ambiguous
    }


def _align_vector_rows(
    canonical_rows: Sequence[Dict[str, Any]],
    bands: Sequence[Dict[str, Any]],
    *,
    threshold: float = 0.55,
    gap_canonical: float = 0.02,
    gap_band: float = 0.05,
) -> Tuple[Dict[int, Tuple[int, float]], int]:
    """按阅读顺序把规范行单调对齐到物理行，返回 {规范行: (物理行, 分数)}。

    关键约束：

    - 一个物理行最多绑定一个规范行，一个规范行最多绑定一个物理行；
    - 两边允许跳过行：规范表的空分隔、无边框标题、跨页重复内容没有物理行；
      OCR 也可能漏掉物理线上的文字，不能反过来迫使邻行错位；
    - 行内采用全行 token 证据，避免重复日期/表头去抢占"最像的某一格"；
    - 末尾的规范重复行不收费，否则 DP 会偏向较晚的那份重复副本。
    """
    row_count, band_count = len(canonical_rows), len(bands)
    negative = -1e9
    dp = [[negative] * (band_count + 1) for _ in range(row_count + 1)]
    back: List[List[Any]] = [[None] * (band_count + 1) for _ in range(row_count + 1)]
    dp[0][0] = 0.0
    for row_index in range(row_count + 1):
        for band_index in range(band_count + 1):
            value = dp[row_index][band_index]
            if value <= negative / 2:
                continue
            if row_index < row_count and value - gap_canonical > dp[row_index + 1][band_index]:
                dp[row_index + 1][band_index] = value - gap_canonical
                back[row_index + 1][band_index] = ("skip_row", row_index, band_index)
            if band_index < band_count and value - gap_band > dp[row_index][band_index + 1]:
                dp[row_index][band_index + 1] = value - gap_band
                back[row_index][band_index + 1] = ("skip_band", row_index, band_index)
            if row_index >= row_count or band_index >= band_count:
                continue
            row_tokens = canonical_rows[row_index]["tokens"]
            band_tokens = bands[band_index]["tokens"]
            if not row_tokens or not band_tokens:
                continue
            score = _similarity(row_tokens, band_tokens)
            if score >= threshold and value + score > dp[row_index + 1][band_index + 1]:
                dp[row_index + 1][band_index + 1] = value + score
                back[row_index + 1][band_index + 1] = ("match", row_index, band_index, score)

    # 半全局路径：物理行都处理完后，规范表剩余的是本页之外的重复/串页行，
    # 不能因为少付了尾部跳过成本而反过来选中后面的重复副本。
    end_row = max(range(row_count + 1), key=lambda index: dp[index][band_count])
    matches: Dict[int, Tuple[int, float]] = {}
    row_index, band_index = end_row, band_count
    while row_index or band_index:
        step = back[row_index][band_index]
        if step is None:
            break
        kind, previous_row, previous_band = step[:3]
        if kind == "match":
            matches[previous_row] = (previous_band, float(step[3]))
        row_index, band_index = previous_row, previous_band
    return matches, end_row


def _locate_vector_outline_table(
    node: Dict[str, Any],
    grid: Dict[str, Any],
    page: Any,
    lines: Sequence[Dict[str, Any]],
    *,
    row_start: int = 0,
    ocr_anchors: Optional[Dict[Tuple[int, int], Dict[str, Any]]] = None,
) -> Tuple[Dict[Tuple[int, int], Dict[str, Any]], Dict[str, Any]]:
    """用真实矢量闭合线框定位规范格。

    不再按“最相似文本”全页贪心配对，而是先把物理闭合格按行分组，再用
    整行文本证据做保持阅读顺序的单调对齐。绑定到物理行之后：

    - 规范一非空格对应物理一整行（MinerU 合并了标签/值或跨列）时，返回该行
      所有真实闭合矩形的并集；
    - 规范非空格数与物理闭合格数相等时，按左右顺序一一绑定；
    - 其他形状不绑定，宁缺勿错。

    OCR 只负责证明“这条规范行对应这条物理行”，不从 OCR 行盒裁剪出假格。
    """
    rects = _vector_rule_rects(page)
    node_box = node.get("bbox") if isinstance(node, dict) else None
    if _is_box(node_box):
        # 同页可能有多张表；只允许把格子落在这张规范表的页面区域内。
        rects = [
            rect for rect in rects
            if float(node_box[0]) - 0.003 <= (float(rect[0]) + float(rect[2])) / 2 <= float(node_box[2]) + 0.003
            and float(node_box[1]) - 0.003 <= (float(rect[1]) + float(rect[3])) / 2 <= float(node_box[3]) + 0.003
        ]
    bands = _vector_row_bands(rects, lines)
    physical_count = sum(len(band["boxes"]) for band in bands)
    located: Dict[Tuple[int, int], Dict[str, Any]] = {}
    if not bands:
        return located, {
            "physical_cells": 0,
            "logical_row_limit": 0,
            "matched_cells": 0,
            "physical_bands": 0,
            "matched_bands": 0,
            "reason": "no-closed-vector-cell",
        }

    cells_by_row: Dict[int, List[Dict[str, Any]]] = {}
    for cell in grid.get("cells") or []:
        cells_by_row.setdefault(int(cell["row"]), []).append(cell)
    canonical_rows = [
        {
            "row": row,
            "cells": sorted(cells_by_row[row], key=lambda cell: int(cell["col"])),
            "tokens": [
                token
                for cell in sorted(cells_by_row[row], key=lambda cell: int(cell["col"]))
                if str(cell.get("text") or "").strip()
                for token in _tokens(cell.get("text"))
            ],
        }
        for row in sorted(cells_by_row)
        if row >= row_start
    ]
    if not canonical_rows:
        return located, {
            "physical_cells": physical_count,
            "logical_row_limit": row_start,
            "matched_cells": 0,
            "physical_bands": len(bands),
            "matched_bands": 0,
        }
    matches, row_limit = _align_vector_rows(canonical_rows, bands)
    matched_bands = 0
    for row_index, (band_index, row_score) in matches.items():
        band = bands[band_index]
        cells = [cell for cell in canonical_rows[row_index]["cells"] if str(cell.get("text") or "").strip()]
        boxes = band["boxes"]
        mapped: List[Tuple[Dict[str, Any], Sequence[float]]] = []
        if len(cells) == 1:
            mapped.append((cells[0], _union(boxes)))
        elif len(cells) == len(boxes):
            mapped.extend(zip(cells, boxes))
        else:
            # 一张物理行里并排画了两组小表（如 Tender Fee / EMD），或
            # 左侧带纵跨多行的表头。此时这条物理行只能解释规范行的一段
            # 连续后缀，不能解释整行。OCR 已单独定位的格是可靠锚点：
            # 只接受一个与所有锚点中心都吻合的唯一连续切片；没有锚点或
            # 有两个同样合理的切片时仍不冒猜。
            box_count = len(boxes)
            candidates: List[Tuple[int, int]] = []
            for start in range(0, len(cells) - box_count + 1):
                subset = cells[start:start + box_count]
                outside = cells[:start] + cells[start + box_count:]
                hits = 0
                valid = True
                for cell, box in zip(subset, boxes):
                    anchor = (ocr_anchors or {}).get((int(cell["row"]), int(cell["col"])))
                    anchor_box = anchor.get("bbox") if isinstance(anchor, dict) else None
                    if not _is_box(anchor_box):
                        continue
                    x = (float(anchor_box[0]) + float(anchor_box[2])) / 2
                    y = (float(anchor_box[1]) + float(anchor_box[3])) / 2
                    if (
                        float(box[0]) - 0.002 <= x <= float(box[2]) + 0.002
                        and float(box[1]) - 0.002 <= y <= float(box[3]) + 0.002
                    ):
                        hits += 1
                    else:
                        valid = False
                        break
                if not valid:
                    continue
                for cell in outside:
                    anchor = (ocr_anchors or {}).get((int(cell["row"]), int(cell["col"])))
                    anchor_box = anchor.get("bbox") if isinstance(anchor, dict) else None
                    if not _is_box(anchor_box):
                        continue
                    x = (float(anchor_box[0]) + float(anchor_box[2])) / 2
                    y = (float(anchor_box[1]) + float(anchor_box[3])) / 2
                    if any(
                        float(box[0]) - 0.002 <= x <= float(box[2]) + 0.002
                        and float(box[1]) - 0.002 <= y <= float(box[3]) + 0.002
                        for box in boxes
                    ):
                        valid = False
                        break
                if valid and hits > 0:
                    candidates.append((start, hits))
            if len(candidates) != 1:
                continue
            start, _hits = candidates[0]
            mapped.extend(zip(cells[start:start + box_count], boxes))
        matched_bands += 1
        for cell, box in mapped:
            located[(int(cell["row"]), int(cell["col"]))] = {
                "bbox": [round(float(value), 6) for value in box],
                "score": round(row_score, 3),
                "confidence": round(row_score, 3),
                "method": "vector_cell",
            }
    # 同一水平带有两组物理闭合格时（Tender Fee / EMD），DP 只能把规范行
    # 绑定到其中一组，另一组成为未使用 band。另有纵向贯穿多行的首列
    # （如 NIT Document）不属于上面按基线分组得到的某一普通行。对这两类
    # 残余闭合格，只做“整组文字 + 规范 colspan 分区完全相等”的唯一匹配：
    # 一个未使用 band 的全部 OCR token 必须恰好等于同一规范行尚未定位
    # 单元格的 token 多重集，并且该行这些格的 colspan 总量恰好等于闭合格
    # 数量。这样 Tender Fee 的 1+2 列可按真实三格分区，纵跨首列也可恢复
    # 完整高度；任何缺字、多字或存在第二个候选的 band 都跳过。
    used_bands = {value[0] for value in matches.values()}
    pending_cells = {
        int(row["row"]): [
            cell for cell in row["cells"]
            if str(cell.get("text") or "").strip()
            and (int(cell["row"]), int(cell["col"])) not in located
        ]
        for row in canonical_rows
    }
    pending_cells = {row: cells for row, cells in pending_cells.items() if cells}
    for band_index, band in enumerate(bands):
        if band_index in used_bands or not band["boxes"]:
            continue
        band_tokens = Counter(band["tokens"])
        if not band_tokens:
            continue
        candidates: List[Tuple[int, List[Dict[str, Any]]]] = []
        for row_number, pending in pending_cells.items():
            if not pending:
                continue
            if sum(max(1, int(cell.get("colspan") or 1)) for cell in pending) != len(band["boxes"]):
                continue
            if Counter(
                token for cell in pending for token in _tokens(cell.get("text"))
            ) == band_tokens:
                candidates.append((row_number, pending))
        if len(candidates) != 1:
            continue
        row_number, pending = candidates[0]
        cursor = 0
        allocations: List[Tuple[Dict[str, Any], Sequence[float]]] = []
        for cell in pending:
            span = max(1, int(cell.get("colspan") or 1))
            part = band["boxes"][cursor:cursor + span]
            cursor += span
            allocations.append((cell, _union(part) if span > 1 else part[0]))
        if cursor != len(band["boxes"]):
            continue
        for cell, box in allocations:
            located[(int(cell["row"]), int(cell["col"]))] = {
                "bbox": [round(float(value), 6) for value in box],
                "score": 1.0,
                "confidence": 1.0,
                "method": "vector_cell",
            }
        pending_cells[row_number] = []
        used_bands.add(band_index)
    # OCR 完整行证据优先于形状猜测：有锚点的格必须落在锚点中心所在的真实
    # 闭合格里。尤其当同一规范行横跨左右两张行基线不同的子表时，按物理带
    # 序号 zip 可能把左表的小格整体错配到右表；锚点吸附同时修正 bbox 和
    # method（使用真实物理整格的矩形，而不是只覆盖文字墨迹的行盒）。
    # 找不到唯一闭合格的锚点仍由调用方的严格 OCR 路径保留；这里明确移除
    # 形状推导的候选，避免向量结果覆盖正确锚点。
    anchored_rects = _anchor_vector_rects(rects, ocr_anchors)
    for key in (ocr_anchors or {}):
        rect = anchored_rects.get(key)
        if rect is None:
            located.pop(key, None)
            continue
        anchor = ocr_anchors[key]
        located[key] = {
            "bbox": [round(float(value), 6) for value in rect],
            "score": round(float(anchor.get("score", 1.0)), 3),
            "confidence": round(float(anchor.get("confidence", 1.0)), 3),
            "method": "vector_cell",
        }
    # 返回绝对行号（不含），而不是切片下标：跨页续接时调用方据此推进
    # 尚未定位的规范行游标；首屏从第 0 行开始与旧行为一致。
    absolute_row_limit = (
        int(canonical_rows[row_limit]["row"])
        if row_limit < len(canonical_rows)
        else max(int(canonical_rows[-1]["row"]) + 1, row_start)
    )
    return located, {
        "physical_cells": physical_count,
        "logical_row_limit": absolute_row_limit,
        "matched_cells": len(located),
        "physical_bands": len(bands),
        "matched_bands": matched_bands,
    }


# ---------------------------------------------------------------------------
# 管线入口
# ---------------------------------------------------------------------------


def _page_text_words(page: Any) -> int:
    try:
        return len(page.get_text("words"))
    except Exception:
        return 0


def locate_graph_nodes_table_cells(
    nodes: Sequence[Dict[str, Any]],
    *,
    pdf_path: Optional[str] = None,
    ocr_client: Optional[PaddleCellOcr] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """用真实 PDF / OCR 坐标重建 ``table_cells``，不改变规范表格内容。

    没有可用 PDF 时回退原 ``estimated`` 行为，保证非 PDF 来源的旧调用兼容。
    存在 PDF 时，不能定位的单元格写 ``bbox=None``，不再用均匀估算伪造坐标。
    """
    if not pdf_path or not Path(str(pdf_path)).is_file():
        return enrich_graph_nodes_table_cells(nodes)
    stats: Dict[str, Any] = {
        "total_tables": 0,
        "enriched": 0,
        "skipped": 0,
        "positioned_tables": 0,
        "unpositioned_tables": 0,
        "total_cells": 0,
        "nonempty_cells": 0,
        "positioned_cells": 0,
        "positioned_nonempty_cells": 0,
        "pdf_tables": 0,
        "ocr_tables": 0,
        "vector_tables": 0,
        "ocr_pages": 0,
        "ocr_error": None,
    }
    if not nodes:
        return list(nodes or []), stats
    updated = [dict(node) for node in nodes]
    try:
        document = fitz.open(str(pdf_path))
    except Exception as exc:
        logger.warning("表格单元格PDF定位：无法打开 %s，回退旧估算: %s", pdf_path, exc)
        return enrich_graph_nodes_table_cells(nodes)
    try:
        if ocr_client is None:
            ocr_client = PaddleCellOcr.from_env()
        page_text_cache: Dict[int, bool] = {}
        page_tables: Dict[int, List[Dict[str, Any]]] = {}
        page_lines_cache: Dict[int, Optional[List[Dict[str, Any]]]] = {}
        for node in updated:
            if str(node.get("block_type") or "").strip() != "table":
                continue
            stats["total_tables"] += 1
            if "table_cells" in node:
                continue
            node.pop("table_cells_confidence", None)
            node.pop("table_cells_layout_status", None)
            html = str(node.get("table_html") or "")
            grid = parse_table_grid(html)
            if not grid["cells"]:
                stats["skipped"] += 1
                continue
            page_index = int(node.get("page_idx") or 0)
            if page_index < 0 or page_index >= len(document):
                stats["skipped"] += 1
                continue
            if page_index not in page_text_cache:
                page_text_cache[page_index] = _page_text_words(document[page_index]) > 5
            page = document[page_index]
            located: Dict[Tuple[int, int], Dict[str, Any]] = {}
            _vector_meta: Dict[str, Any] = {}
            _digital_meta: Dict[str, Any] = {}
            source = TABLE_CELLS_SOURCE_UNPOSITIONED
            if page_text_cache[page_index]:
                located = _locate_digital_table(page, node, grid, meta=_digital_meta)
                if located:
                    source = TABLE_CELLS_SOURCE_PDF
                    # PyMuPDF 在同一逻辑表跨页时只返回当前页行列。若 MinerU
                    # 把后续页并入同一个规范节点，则只对尚未对齐的规范行
                    # 后缀继续读取后面真实文本页的 fitz 单元格。
                    continuation = int(_digital_meta.get("row_limit") or 0)
                    max_grid_row = max(
                        (int(cell["row"]) for cell in grid["cells"]),
                        default=-1,
                    )
                    next_page = page_index + 1
                    while continuation <= max_grid_row and next_page < len(document):
                        if next_page not in page_text_cache:
                            page_text_cache[next_page] = _page_text_words(document[next_page]) > 5
                        if not page_text_cache[next_page]:
                            break
                        _continuation_meta: Dict[str, Any] = {}
                        continuation_cells = _locate_digital_table(
                            document[next_page],
                            node,
                            grid,
                            row_start=continuation,
                            meta=_continuation_meta,
                        )
                        next_limit = int(_continuation_meta.get("row_limit") or continuation)
                        if not continuation_cells or next_limit <= continuation:
                            break
                        for hit in continuation_cells.values():
                            hit["page_idx"] = next_page
                        located.update(continuation_cells)
                        continuation = next_limit
                        next_page += 1
            # 图片页（以及数字页 fitz 完全匹配失败时）才请求 OCR；行盒按页缓存。
            if not located and ocr_client is not None and ocr_client.config.enabled and _is_box(node.get("bbox")):
                try:
                    if page_index not in page_lines_cache:
                        page_lines_cache[page_index] = ocr_client.lines_for_page(document, Path(str(pdf_path)), page_index)
                        stats["ocr_pages"] += 1
                    all_lines = page_lines_cache[page_index] or []
                    if page_index not in page_tables:
                        page_tables[page_index] = [
                            peer for peer in updated
                            if str(peer.get("block_type") or "").strip() == "table"
                            and int(peer.get("page_idx") or 0) == page_index
                            and _is_box(peer.get("bbox"))
                        ]
                    lines = _ocr_lines_for_node(all_lines, page_tables[page_index], node)
                    # 转曲页没有文本层，find_tables() 也找不到由填充条组成的规则线。
                    # 先恢复真实闭合矢量格，再沿用 OCR 行做严格文字证据匹配。
                    ocr_located = _locate_ocr_table(node, grid, lines)
                    vector_located, _vector_meta = _locate_vector_outline_table(
                        node, grid, page, lines, ocr_anchors=ocr_located
                    )
                    # 矢量闭合格优先（框来自表格线）；没有闭合格证据的规范格仍可
                    # 沿用原有严格行盒路径，二者均为一对一，不互相覆盖。
                    located = dict(ocr_located)
                    located.update(vector_located)
                    row_limit = int(_vector_meta.get("logical_row_limit") or 0)
                    if row_limit:
                        # 只接受真实闭合格容量能容纳的规范行前缀；超出部分是
                        # MinerU 串页/重复产出的逻辑副本，不属于本页物理证据。
                        located = {key: value for key, value in located.items() if key[0] < row_limit}
                    if vector_located:
                        source = TABLE_CELLS_SOURCE_VECTOR
                        # MinerU 偶尔把跨页的同一张长表合进一个 node（例如
                        # doc-paradip:15:1 覆盖物理页16–18）。首屏定位到
                        # row_limit 后，只对**尚未处理的规范行后缀**继续在后续
                        # 真实页上按同一矢量闭合格/OCR证据对齐；每个命中的
                        # cell 带自己的 page_idx，不把后页坐标冒充成本页。
                        # 后缀对齐避免同模板行（NA/日期重复）回跳到前页副本。
                        continuation = int(row_limit)
                        max_row = max((int(cell["row"]) for cell in grid["cells"]), default=-1)
                        next_page = page_index + 1
                        if vector_located and continuation <= max_row:
                            while next_page < len(document):
                                if next_page not in page_lines_cache:
                                    page_lines_cache[next_page] = ocr_client.lines_for_page(
                                        document, Path(str(pdf_path)), next_page
                                    )
                                    stats["ocr_pages"] += 1
                                cont_all_lines = page_lines_cache[next_page] or []
                                cont_lines = _ocr_lines_for_node(cont_all_lines, [node], node)
                                cont_vec, cont_meta = _locate_vector_outline_table(
                                    node, grid, document[next_page], cont_lines, row_start=continuation
                                )
                                if not cont_vec:
                                    # 极少数表尾（如 Created By/Designation）继续到
                                    # 下一页顶部，但 MinerU 的原始 node bbox 仍停在
                                    # 上一页底部。对此只在下页顶部、且整个剩余后缀
                                    # 都能由该页真实 OCR 行完整覆盖时接受续接。
                                    remaining_rows = range(continuation, max_row + 1)
                                    expected = {
                                        (int(cell["row"]), int(cell["col"]))
                                        for cell in grid["cells"]
                                        if int(cell["row"]) in remaining_rows
                                        and str(cell.get("text") or "").strip()
                                    }
                                    top_ocr = _locate_ocr_table(
                                        node, grid, cont_all_lines,
                                        row_start=continuation, row_end=max_row + 1,
                                    )
                                    top_ocr = {
                                        key: value for key, value in top_ocr.items()
                                        if float(value["bbox"][3]) <= 0.15
                                    }
                                    original_bbox = node.get("bbox") if isinstance(node, dict) else None
                                    if (
                                        expected
                                        and expected.issubset(top_ocr)
                                        and _is_box(original_bbox)
                                        and float(original_bbox[3]) >= 0.85
                                    ):
                                        for value in top_ocr.values():
                                            value["page_idx"] = next_page
                                        # 只取剩余规范行需要的格；一个多余的相邻
                                        # 文本格不应把尾巴带进这张表。
                                        located.update({
                                            key: value for key, value in top_ocr.items()
                                            if key in expected
                                        })
                                        continuation = max_row + 1
                                        _vector_meta["logical_row_limit"] = continuation
                                    break
                                cont_end = int(cont_meta.get("logical_row_limit") or continuation)
                                if cont_end <= continuation:
                                    break
                                cont_located = _locate_ocr_table(
                                    node, grid, cont_lines, row_start=continuation, row_end=cont_end
                                )
                                cont = {
                                    key: value for key, value in cont_located.items()
                                    if continuation <= key[0] < cont_end
                                }
                                cont.update(cont_vec)
                                for value in cont.values():
                                    value["page_idx"] = next_page
                                located.update(cont)
                                continuation = cont_end
                                _vector_meta["logical_row_limit"] = continuation
                                if continuation > max_row:
                                    break
                                next_page += 1
                    elif ocr_located:
                        source = TABLE_CELLS_SOURCE_OCR
                except Exception as exc:
                    stats["ocr_error"] = str(exc)
                    logger.warning("表格单元格OCR定位失败 page=%s: %s", page_index, exc)
            output_cells: List[Dict[str, Any]] = []
            for canonical in sorted(grid["cells"], key=lambda c: (int(c["row"]), int(c["col"]))):
                row, col = int(canonical["row"]), int(canonical["col"])
                text = str(canonical.get("text") or "")
                hit = located.get((row, col))
                cell: Dict[str, Any] = {
                    "row": row,
                    "col": col,
                    "rowspan": int(canonical.get("rowspan") or 1),
                    "colspan": int(canonical.get("colspan") or 1),
                    "page_idx": int(hit.get("page_idx", page_index)) if hit is not None else page_index,
                    "bbox": None,
                    "text": text,
                }
                if hit is not None:
                    cell["bbox"] = hit["bbox"]
                    cell["position_status"] = "positioned"
                    cell["position_status_reason"] = None
                    cell["position_method"] = hit.get("method")
                    if "confidence" in hit:
                        cell["position_confidence"] = hit["confidence"]
                    cell["position_score"] = hit.get("score")
                else:
                    cell["position_status"] = "unpositioned"
                    if not text.strip():
                        cell["position_status_reason"] = "empty-canonical-cell-no-physical-evidence"
                    elif source == TABLE_CELLS_SOURCE_VECTOR:
                        cell["position_status_reason"] = "vector-cells-recovered-but-logical-cell-not-uniquely-matched"
                    elif source == TABLE_CELLS_SOURCE_OCR:
                        cell["position_status_reason"] = "ocr-line-not-uniquely-contained-in-this-cell"
                    elif page_text_cache.get(page_index):
                        cell["position_status_reason"] = "no-matching-physical-pdf-cell"
                    else:
                        cell["position_status_reason"] = "no-reliable-physical-geometry-for-page"
                output_cells.append(cell)
            if not output_cells:
                stats["skipped"] += 1
                continue
            positioned = sum(1 for cell in output_cells if _is_box(cell.get("bbox")))
            nonempty = sum(1 for cell in output_cells if str(cell.get("text") or "").strip())
            node["table_cells"] = output_cells
            node["table_cells_source"] = source
            if positioned:
                stats["enriched"] += 1
                stats["positioned_tables"] += 1
                if source == TABLE_CELLS_SOURCE_VECTOR:
                    stats["vector_tables"] += 1
                elif source == TABLE_CELLS_SOURCE_OCR:
                    stats["ocr_tables"] += 1
                elif source == TABLE_CELLS_SOURCE_PDF:
                    stats["pdf_tables"] += 1
            else:
                stats["unpositioned_tables"] += 1
                node["table_cells_confidence"] = TABLE_CELLS_CONFIDENCE_LOW
                node["table_cells_layout_status"] = TABLE_CELLS_LAYOUT_UNUSABLE
            stats["total_cells"] += len(output_cells)
            stats["nonempty_cells"] += nonempty
            stats["positioned_cells"] += positioned
            stats["positioned_nonempty_cells"] += sum(
                1 for cell in output_cells if str(cell.get("text") or "").strip() and _is_box(cell.get("bbox"))
            )
            if 0 < positioned < len(output_cells):
                node["table_cells_layout_status"] = TABLE_CELLS_LAYOUT_PARTIAL
            if positioned < len(output_cells):
                node["table_cells_unpositioned_count"] = len(output_cells) - positioned
                node["table_cells_unpositioned_nonempty_count"] = sum(
                    1
                    for cell in output_cells
                    if str(cell.get("text") or "").strip() and not _is_box(cell.get("bbox"))
                )
                node["table_cells_status_reasons"] = sorted({
                    str(cell["position_status_reason"])
                    for cell in output_cells
                    if cell.get("position_status_reason")
                })
            _row_limit = int(_vector_meta.get("logical_row_limit") or 0)
            if _row_limit:
                node["table_cells_physical_row_limit"] = _row_limit
                node["table_cells_visible_logical_count"] = sum(
                    1 for cell in output_cells if int(cell["row"]) < _row_limit
                )
    finally:
        document.close()
    return updated, stats


__all__ = [
    "PaddleCellOcr",
    "TableCellOcrConfig",
    "TABLE_CELLS_SOURCE_OCR",
    "TABLE_CELLS_SOURCE_PDF",
    "TABLE_CELLS_SOURCE_VECTOR",
    "locate_graph_nodes_table_cells",
    "normalize_ocr_lines",
]
