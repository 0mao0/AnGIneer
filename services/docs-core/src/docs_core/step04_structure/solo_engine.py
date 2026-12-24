"""
原始解析文件到结构化结果对象的构建器

核心算法：
- 无限深度层级推断
- 编号段落提升
- parent/title_path/explain_for 推断

输出：结构化结果对象（nodes, edges, index_rows, stats）。
04 的落盘真相是 doc_blocks_graph.jsonl + meta（由 solo2json 投影）。
"""
import datetime as dt
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple, TYPE_CHECKING

if TYPE_CHECKING:
    from ai_inference.llm_client import LLMClient

from docs_core.step04_structure.shared.page_role_classifier import (
    PageRole, classify_page_roles, detect_body_start_page, is_page_furniture,
    page_role_for_block, resolve_document_part,
)
from docs_core.step04_structure.shared.table_cells import table_html_to_plain_text
from docs_core.step04_structure.shared.table_recovery import (
    SOURCE_CONTENT_LIST_V1,
    SOURCE_CONTENT_LIST_V2,
    recover_table_html_assets,
)


def now_iso() -> str:
    """返回UTC时区的ISO时间字符串。"""
    return dt.datetime.now(dt.timezone.utc).isoformat()


def read_json(path: Path) -> Any:
    """读取并解析JSON文件。"""
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def extract_plain_text(block_type: str, content: dict[str, Any]) -> str:
    """按块类型提取可读纯文本。"""
    def collect_from_any(node: Any) -> list[str]:
        """递归收集任意结构中的文本片段。"""
        parts: list[str] = []
        if isinstance(node, str):
            parts.append(node)
            return parts
        if isinstance(node, list):
            for item in node:
                parts.extend(collect_from_any(item))
            return parts
        if isinstance(node, dict):
            for key in ("content", "text", "value"):
                val = node.get(key)
                if isinstance(val, str):
                    parts.append(val)
            for key in ("item_content", "list_items", "children", "spans"):
                val = node.get(key)
                if isinstance(val, (list, dict, str)):
                    parts.extend(collect_from_any(val))
            return parts
        return parts

    def collect_from_spans(spans: Any) -> str:
        """拼接span数组中的文本内容（行内公式保留 `$` 定界）。

        2026-09-17 实踩（A 层解析回归首次跑）：拍平时把 span 的 `type=equation_inline`
        丢掉后，`再算 $20+7=27$ 。` 变成 `再算   20+7=27 。`——markdown 投影与检索文本
        都再也分不出哪段是公式。后果：官方口径按"公式块"取到的是**带中文上下文的整行**，
        该页公式 Edit_dist 0.60（MinerU 0.14）；全批实测 MinerU 原文 2328 个 `$`，
        我们的 md 只剩 22 个（73 篇受影响）。
        """
        if not isinstance(spans, list):
            return ""
        parts: list[str] = []
        for item in spans:
            if isinstance(item, dict):
                val = item.get("content")
                if not isinstance(val, str):
                    continue
                span_type = str(item.get("type") or "")
                # 只补行内公式（equation_interline 自带定界，重复包裹会变 $$…$$）
                if "equation" in span_type and "interline" not in span_type:
                    stripped = val.strip()
                    if stripped and "$" not in stripped:
                        parts.append(f"${stripped}$")
                        continue
                parts.append(val)
            elif isinstance(item, str):
                parts.append(item)
        return "".join(parts).strip()

    if block_type == "title":
        return collect_from_spans(content.get("title_content"))
    if block_type == "paragraph":
        return collect_from_spans(content.get("paragraph_content"))
    if block_type == "page_header":
        return collect_from_spans(content.get("page_header_content"))
    if block_type == "page_footer":
        return collect_from_spans(content.get("page_footer_content"))
    if block_type == "page_number":
        return collect_from_spans(content.get("page_number_content"))
    if block_type in ("list", "index"):
        items = content.get("list_items")
        if isinstance(items, (list, dict)):
            txt = collect_from_any(items)
            merged = " ".join(x.strip() for x in txt if isinstance(x, str) and x.strip()).strip()
            merged = re.sub(r"\s+", " ", merged)
            return merged
        return ""
    if block_type == "equation_interline":
        v = content.get("math_content")
        return v.strip() if isinstance(v, str) else ""
    if block_type == "table":
        cap = collect_from_spans(content.get("table_caption"))
        foot = collect_from_spans(content.get("table_footnote"))
        body = table_html_to_plain_text(
            content.get("html") or content.get("table_html") or content.get("table_body")
        )
        return " ".join([x for x in [cap, body, foot] if x]).strip()
    if block_type == "image":
        cap = collect_from_spans(content.get("image_caption"))
        foot = collect_from_spans(content.get("image_footnote"))
        return " ".join([x for x in [cap, foot] if x]).strip()
    # 以下五类此前没有分支，落到末尾 return "" 被整条吃掉：content_json 里有内容，但 plain_text
    # 为空 → build_node_text（graph_rebuilder.py）取不到 → canonical chunk 为空 → FTS/向量索引里
    # 没有这段；markdown 投影同样只读 plain_text，也不含。实测后果（2026-09-12 结构层评测）：
    # 参考文献脚注（page_footnote）、旁注（page_aside_text）、图表标题（chart_caption）、
    # 代码与算法正文全部不可检索、不可见——这些恰恰是高价值检索目标。
    if block_type == "chart":
        cap = collect_from_spans(content.get("chart_caption"))
        foot = collect_from_spans(content.get("chart_footnote"))
        return " ".join([x for x in [cap, foot] if x]).strip()
    if block_type == "page_footnote":
        return collect_from_spans(content.get("page_footnote_content"))
    if block_type == "page_aside_text":
        return collect_from_spans(content.get("page_aside_text_content"))
    if block_type == "code":
        cap = collect_from_spans(content.get("code_caption"))
        body = collect_from_spans(content.get("code_content"))
        return " ".join([x for x in [cap, body] if x]).strip()
    if block_type == "algorithm":
        cap = collect_from_spans(content.get("algorithm_caption"))
        body = collect_from_spans(content.get("algorithm_content"))
        return " ".join([x for x in [cap, body] if x]).strip()
    return ""


def parse_bbox(raw_bbox: Any) -> tuple[float, float, float, float]:
    """把bbox转换为四元浮点坐标。"""
    if not isinstance(raw_bbox, list) or len(raw_bbox) != 4:
        return 0.0, 0.0, 0.0, 0.0
    return tuple(float(v) for v in raw_bbox)  # type: ignore[return-value]


def normalize_match_text(text: str) -> str:
    """归一化文本以提高跨源匹配稳定性。"""
    if not text:
        return ""
    compact = re.sub(r"\s+", "", text)
    compact = re.sub(r"[，。；：、“”‘’（）()\[\]【】<>《》,.;:!?！？·—\-~]", "", compact)
    return compact.strip().lower()


def extract_layout_text(payload: Any) -> str:
    """从 layout 块中提取可比对文本。"""
    fragments: list[str] = []

    def collect(node: Any) -> None:
        if isinstance(node, str):
            val = node.strip()
            if val:
                fragments.append(val)
            return
        if isinstance(node, list):
            for item in node:
                collect(item)
            return
        if isinstance(node, dict):
            for key in ("content", "text", "value"):
                value = node.get(key)
                if isinstance(value, str) and value.strip():
                    fragments.append(value.strip())
            for key in ("spans", "lines", "blocks", "children"):
                value = node.get(key)
                if isinstance(value, (list, dict, str)):
                    collect(value)

    collect(payload)
    if not fragments:
        return ""
    merged = " ".join(fragments)
    return re.sub(r"\s+", " ", merged).strip()


def collect_text_fragments(payload: Any) -> list[str]:
    """递归收集任意结构中的文本片段。"""
    fragments: list[str] = []

    def collect(node: Any) -> None:
        if isinstance(node, str):
            value = node.strip()
            if value:
                fragments.append(value)
            return
        if isinstance(node, list):
            for item in node:
                collect(item)
            return
        if isinstance(node, dict):
            for key in ("content", "text", "value"):
                value = node.get(key)
                if isinstance(value, str) and value.strip():
                    fragments.append(value.strip())
            for value in node.values():
                if isinstance(value, (list, dict, str)):
                    collect(value)

    collect(payload)
    return list(dict.fromkeys(fragments))


def extract_media_fragment_text(payload: Any) -> str:
    """把 caption/footnote 片段数组拼成纯文本（与 plain_text 中的表题/表注一致）。"""
    if isinstance(payload, str):
        return payload.strip()
    if not isinstance(payload, list):
        return ""
    parts: list[str] = []
    for item in payload:
        if isinstance(item, dict):
            value = item.get("content")
            if isinstance(value, str) and value.strip():
                parts.append(value.strip())
        elif isinstance(item, str) and item.strip():
            parts.append(item.strip())
    return "".join(parts).strip() if parts else ""


def build_related_text_needles(values: list[str]) -> list[str]:
    """把文本片段转换为可用于跨块匹配的归一化候选。"""
    needles = [normalize_match_text(value) for value in values if normalize_match_text(value)]
    filtered = [value for value in needles if len(value) >= 2]
    filtered.sort(key=len, reverse=True)
    return list(dict.fromkeys(filtered))


def is_caption_like_text(value: str) -> bool:
    """判断文本是否看起来像图表题注编号。"""
    return bool(re.match(r"^(图|表|figure|table)\s*[0-9a-z\u4e00-\u9fa5]", value, re.IGNORECASE))


def matches_related_text(row_text: str, needles: list[str]) -> bool:
    """判断候选行文本是否命中图表 caption 或 footnote 文本。"""
    if not row_text or not needles:
        return False
    return any(
        needle in row_text
        or (len(row_text) >= 10 and row_text in needle)
        or (is_caption_like_text(row_text) and needle.startswith(row_text[: min(len(row_text), 32)]))
        for needle in needles
    )


def is_struct_heading_candidate(block_type: str, text: str) -> bool:
    """判断候选块是否更像结构标题而非图表题注或脚注。"""
    normalized_type = str(block_type or "").strip().lower()
    if normalized_type == "title":
        return True
    if normalized_type not in {"paragraph", "list", "list_item"}:
        return False
    return infer_struct_level(text) is not None


# 几何兜底参数（页面尺寸归一）：与宿主框的垂直间距上限 / 候选水平重叠占比下限 / 候选高度上限
# 间距 4.5% 与高度 6% 取自 GT 实测：OmniDocBench 200 页 caption 高度中位 1.7% 页高、p90 5.5%，
# 而正文段落普遍更高——不限高时报版"图在上、正文在下"会被整段挂成题注（实测 74→58 处，
# 但仍有约四成指向 GT 标的正文，见 docs/parse-struct-eval.md 的"题注指针"节取舍表）。
_MEDIA_CAPTION_GAP_MAX = 0.045
_MEDIA_CAPTION_OVERLAP_MIN = 0.5
_MEDIA_CAPTION_MAX_HEIGHT = 0.06
_MEDIA_CAPTION_MAX_CHARS = 0        # 0 = 不限；非 0 时超过该字数的候选不当题注


def media_row_bbox_norm(row: dict[str, Any]) -> tuple[float, float, float, float] | None:
    """把行内的绝对 bbox 归一成页面尺度（与 build_structured_from_rawfiles 的 nx/ny 同口径）。

    **不要改成读 `row["bbox"]`**：结构行里从来没有这个键（只有 bbox_abs_x1..y2 +
    page_width/page_height），2026-09-17 P2 首版就是这么写的，几何兜底因此全程空转、
    200 页 A/B 精确 Δ0 却查不出原因。需要归一化口径时改这里，并同步 nx/ny 那段。
    """
    try:
        ax1 = float(row["bbox_abs_x1"])
        ay1 = float(row["bbox_abs_y1"])
        ax2 = float(row["bbox_abs_x2"])
        ay2 = float(row["bbox_abs_y2"])
    except (KeyError, TypeError, ValueError):
        return None
    page_width = float(row.get("page_width") or 0.0)
    page_height = float(row.get("page_height") or 0.0)
    if page_width > 0 and page_height > 0 and (ax2 > page_width * 1.2 or ay2 > page_height * 1.2):
        # 部分页给的是 1000 尺度坐标（见 build_structured_from_rawfiles 的 use_1000_scale）
        return (ax1 / 1000.0, ay1 / 1000.0, ax2 / 1000.0, ay2 / 1000.0)
    if not page_width or not page_height:
        return None
    return (ax1 / page_width, ay1 / page_height, ax2 / page_width, ay2 / page_height)


def geometric_caption_uid(row: dict[str, Any], rows: list[dict[str, Any]], block_type: str) -> str:
    """按几何位置找图/表的题注块（文本匹配失败时的兜底，2026-09-17 P2）。

    背景：题注原本**只能**靠文本匹配挂指针（needles 来自 MinerU 的 caption 字段），
    MinerU 不给该字段时原实现直接 `return {}`。而题注在版面上就是紧贴图/表的那块文字，
    位置本身就够判别。200 页 A② A/B：figure_caption 召回 54.67%→62.67%、
    table_caption 58.49%→79.25%，text_block 召回不变。

    规则（宁可漏也不乱挂——挂错只是预览多一块高亮，指针不进 canonical/检索文本）：
    - 同一页；候选是文本类块（排除图表/页眉页脚/页码/结构标题）
    - 候选与你水平方向重叠 ≥ 候选宽度的 50%（题注与宿主同栏）
    - 垂直间距 ≤ 4.5% 页高、候选自身高度 ≤ 6% 页高（太高的是正文）
    - 图题优先取下方、表题优先取上方（中文排版惯例），该侧没有再看另一侧
    - 只取最近的一块
    """
    if block_type not in {"image", "table"}:
        return ""
    norm = media_row_bbox_norm(row)
    if norm is None:
        return ""
    x0, y0, x1, y1 = norm
    page_idx = int(row.get("page_idx", -1) or -1)
    host_uid = str(row.get("block_uid") or "").strip()
    excluded_types = {"image", "table", "header", "footer", "page_header", "page_number"}

    best_key: tuple[int, float] | None = None
    best_uid = ""
    for candidate in rows:
        cand_uid = str(candidate.get("block_uid") or candidate.get("id") or "").strip()
        if not cand_uid or cand_uid == host_uid:
            continue
        if int(candidate.get("page_idx", -1) or -1) != page_idx:
            continue
        cand_type = str(candidate.get("block_type") or candidate.get("type") or "").strip().lower()
        if cand_type in excluded_types:
            continue
        cand_text = str(candidate.get("plain_text") or candidate.get("text") or "").strip()
        if not cand_text or is_struct_heading_candidate(cand_type, cand_text):
            continue
        if _MEDIA_CAPTION_MAX_CHARS and len(cand_text) > _MEDIA_CAPTION_MAX_CHARS:
            continue
        cand_norm = media_row_bbox_norm(candidate)
        if cand_norm is None:
            continue
        cx0, cy0, cx1, cy1 = cand_norm
        if (cy1 - cy0) > _MEDIA_CAPTION_MAX_HEIGHT:
            continue        # 太高的块是正文，不是题注（见 _MEDIA_CAPTION_MAX_HEIGHT 注释）
        overlap = min(x1, cx1) - max(x0, cx0)
        width = cx1 - cx0
        if overlap <= 0 or width <= 0 or overlap / width < _MEDIA_CAPTION_OVERLAP_MIN:
            continue
        gap_below, gap_above = cy0 - y1, y0 - cy1
        # 图题在下、表题在上；间距必须为正且不超过上限
        gaps = ([(gap_below, 0), (gap_above, 1)] if block_type == "image"
                else [(gap_above, 0), (gap_below, 1)])
        for gap, side in gaps:
            if 0 <= gap <= _MEDIA_CAPTION_GAP_MAX:
                key = (side, round(gap, 6))     # 先惯用侧（0），再比间距
                if best_key is None or key < best_key:
                    best_key, best_uid = key, cand_uid
                break
    return best_uid


def collect_media_related_block_refs(row: dict[str, Any], rows: list[dict[str, Any]]) -> dict[str, list[str]]:
    """为图表块收集同页 caption 与 footnote 的关联 block_uid。"""
    block_type = str(row.get("block_type") or "").strip().lower()
    if block_type not in {"image", "table"}:
        return {}

    content_json = row.get("content_json") if isinstance(row.get("content_json"), dict) else {}
    caption_key = "table_caption" if block_type == "table" else "image_caption"
    footnote_key = "table_footnote" if block_type == "table" else "image_footnote"
    caption_needles = build_related_text_needles(collect_text_fragments(content_json.get(caption_key)))
    footnote_needles = build_related_text_needles(collect_text_fragments(content_json.get(footnote_key)))
    # 原先这里直接 return {}——MinerU 没给 caption 文本就没有任何题注关联（P2 修）。
    # 现在改成：题注为空时留到下面走几何兜底；只想挂 footnote 的情况照旧继续。
    if not caption_needles and not footnote_needles:
        geo_uid = geometric_caption_uid(row, rows, block_type)
        return {"caption_block_uids": [geo_uid]} if geo_uid else {}

    block_uid = str(row.get("block_uid") or "").strip()
    page_idx = int(row.get("page_idx", -1) or -1)
    excluded_types = {"image", "table", "header", "footer", "page_header", "page_number"}
    caption_refs: list[str] = []
    footnote_refs: list[str] = []

    for candidate in rows:
        candidate_uid = str(candidate.get("block_uid") or candidate.get("id") or "").strip()
        if not candidate_uid or candidate_uid == block_uid:
            continue
        candidate_page_idx = int(candidate.get("page_idx", -1) or -1)
        if candidate_page_idx != page_idx:
            continue
        candidate_type = str(candidate.get("block_type") or candidate.get("type") or "").strip().lower()
        if candidate_type in excluded_types:
            continue
        candidate_text_raw = str(candidate.get("plain_text") or candidate.get("text") or "").strip()
        if not candidate_text_raw:
            continue
        if is_struct_heading_candidate(candidate_type, candidate_text_raw):
            continue
        candidate_text = normalize_match_text(candidate_text_raw)
        if caption_needles and matches_related_text(candidate_text, caption_needles):
            caption_refs.append(candidate_uid)
        if footnote_needles and matches_related_text(candidate_text, footnote_needles):
            footnote_refs.append(candidate_uid)

    # 文本一个都没匹配上且 MinerU 也没给 caption 文本 → 退到几何兜底
    # （2026-09-17 P2：这类页占 GT 题注的绝大多数，原实现直接 return {}）
    if not caption_refs and not caption_needles:
        geo_uid = geometric_caption_uid(row, rows, block_type)
        if geo_uid:
            caption_refs = [geo_uid]

    result: dict[str, list[str]] = {}
    if caption_refs:
        result["caption_block_uids"] = list(dict.fromkeys(caption_refs))
    if footnote_refs:
        result["footnote_block_uids"] = list(dict.fromkeys(footnote_refs))
    return result

# 为图表 caption 或 footnote 构造用于匹配 model.json 的文本候选。
def build_media_text_needles(payload: Any) -> list[str]:
    """为图表 caption 或 footnote 构造用于匹配 model.json 的文本候选。"""
    fragments = collect_text_fragments(payload)
    merged = "".join(fragment.strip() for fragment in fragments if fragment and fragment.strip()).strip()
    values = [*fragments]
    if merged:
        values.append(merged)
    return build_related_text_needles(values)

# 从任意结构中提取 bbox 列表。
def extract_media_bbox_list(payload: Any) -> list[list[float]]:
    """从任意结构中提取 bbox 列表。"""
    if not isinstance(payload, list):
        return []
    results: list[list[float]] = []
    for item in payload:
        if not isinstance(item, (list, tuple)) or len(item) < 4:
            continue
        try:
            bbox = [float(item[0]), float(item[1]), float(item[2]), float(item[3])]
        except (TypeError, ValueError):
            continue
        results.append(bbox)
    return results

# 从 model.json 提取页面级图表与题注候选流。
def build_model_media_candidate_map(model_payload: Any) -> dict[int, list[dict[str, Any]]]:
    """从 model.json 提取页面级图表与题注候选流。"""
    if not isinstance(model_payload, list):
        return {}
    allowed_types = {"image", "table", "image_caption", "image_footnote", "table_caption", "table_footnote"}
    page_map: dict[int, list[dict[str, Any]]] = {}
    for page_idx, page_items in enumerate(model_payload):
        if not isinstance(page_items, list):
            continue
        page_candidates: list[dict[str, Any]] = []
        for seq, item in enumerate(page_items):
            if not isinstance(item, dict):
                continue
            item_type = str(item.get("type") or "").strip().lower()
            if item_type not in allowed_types:
                continue
            bbox = parse_bbox(item.get("bbox"))
            if not any(bbox):
                continue
            text = str(item.get("content") or "").strip()
            normalized_text = normalize_match_text(text)
            page_candidates.append({
                "seq": seq,
                "kind": item_type,
                "bbox": [bbox[0], bbox[1], bbox[2], bbox[3]],
                "text": text,
                "normalized_text": normalized_text
            })
        if page_candidates:
            page_map[page_idx] = page_candidates
    return page_map

# 按文本从 model.json 候选中解析图表 caption/footnote 的 bbox 列表。
# 按页面顺序把 model.json 中的 caption/footnote bbox 对齐到 content_list 图表块。
def build_order_aligned_media_bbox_map(
    page_blocks: list[dict[str, Any]],
    page_candidates: list[dict[str, Any]]
) -> dict[int, dict[str, list[list[float]]]]:
    """按页面顺序把 model.json 中的 caption/footnote bbox 对齐到 content_list 图表块。"""
    if not page_blocks or not page_candidates:
        return {}

    main_kinds = {"image", "table"}
    related_to_main = {
        "image_caption": "image",
        "image_footnote": "image",
        "table_caption": "table",
        "table_footnote": "table",
    }

    block_targets_by_kind: dict[str, list[dict[str, Any]]] = {"image": [], "table": []}
    model_anchors_by_kind: dict[str, list[dict[str, Any]]] = {"image": [], "table": []}

    for block_index, block in enumerate(page_blocks, start=1):
        if not isinstance(block, dict):
            continue
        block_type = str(block.get("type") or "").strip().lower()
        if block_type in main_kinds:
            block_targets_by_kind[block_type].append({
                "block_index": block_index,
                "kind": block_type
            })

    for candidate in page_candidates:
        candidate_kind = str(candidate.get("kind") or "").strip().lower()
        if candidate_kind in main_kinds:
            model_anchors_by_kind[candidate_kind].append(candidate)

    aligned_targets_by_kind: dict[str, list[dict[str, Any]]] = {"image": [], "table": []}
    for kind in ("image", "table"):
        block_targets = block_targets_by_kind[kind]
        anchor_targets = model_anchors_by_kind[kind]
        for index, block_target in enumerate(block_targets):
            if index >= len(anchor_targets):
                break
            aligned_targets_by_kind[kind].append({
                **block_target,
                "anchor_seq": int(anchor_targets[index].get("seq", index)),
                "anchor_bbox": anchor_targets[index].get("bbox"),
            })

    def candidate_sort_key(item: dict[str, Any]) -> tuple[float, float]:
        bbox = item.get("bbox")
        if isinstance(bbox, list) and len(bbox) >= 4:
            cy = (float(bbox[1]) + float(bbox[3])) / 2.0
            cx = (float(bbox[0]) + float(bbox[2])) / 2.0
            return cy, cx
        return 0.0, 0.0

    def score_candidate_to_target(candidate: dict[str, Any], target: dict[str, Any]) -> tuple[float, float, float]:
        candidate_seq = int(candidate.get("seq", 0))
        target_seq = int(target.get("anchor_seq", 0))
        seq_gap = abs(candidate_seq - target_seq)
        candidate_bbox = candidate.get("bbox")
        target_bbox = target.get("anchor_bbox")
        vertical_gap = 0.0
        horizontal_gap = 0.0
        if isinstance(candidate_bbox, list) and len(candidate_bbox) >= 4 and isinstance(target_bbox, list) and len(target_bbox) >= 4:
            candidate_cy = (float(candidate_bbox[1]) + float(candidate_bbox[3])) / 2.0
            target_cy = (float(target_bbox[1]) + float(target_bbox[3])) / 2.0
            candidate_cx = (float(candidate_bbox[0]) + float(candidate_bbox[2])) / 2.0
            target_cx = (float(target_bbox[0]) + float(target_bbox[2])) / 2.0
            vertical_gap = abs(candidate_cy - target_cy)
            horizontal_gap = abs(candidate_cx - target_cx)
        return seq_gap, vertical_gap, horizontal_gap

    aligned_map: dict[int, dict[str, list[list[float]]]] = {}
    related_candidates = [
        candidate for candidate in page_candidates
        if str(candidate.get("kind") or "").strip().lower() in related_to_main
    ]
    related_candidates.sort(key=candidate_sort_key)

    for candidate in related_candidates:
        candidate_kind = str(candidate.get("kind") or "").strip().lower()
        main_kind = related_to_main[candidate_kind]
        aligned_targets = aligned_targets_by_kind.get(main_kind, [])
        if not aligned_targets:
            continue
        best_target = min(
            aligned_targets,
            key=lambda target: score_candidate_to_target(candidate, target)
        )
        bbox = candidate.get("bbox")
        if not isinstance(bbox, list) or len(bbox) < 4:
            continue
        value_key = "caption_bboxes" if "caption" in candidate_kind else "footnote_bboxes"
        aligned_map.setdefault(int(best_target["block_index"]), {}).setdefault(value_key, []).append([
            float(bbox[0]),
            float(bbox[1]),
            float(bbox[2]),
            float(bbox[3]),
        ])

    return aligned_map


def resolve_media_region_bboxes(
    page_candidates: list[dict[str, Any]],
    kind: str,
    payload: Any
) -> list[list[float]]:
    """按文本从 model.json 候选中解析图表 caption/footnote 的 bbox 列表。"""
    if not page_candidates:
        return []
    needles = build_media_text_needles(payload)
    if not needles:
        return []
    matches: list[list[float]] = []
    for candidate in page_candidates:
        if str(candidate.get("kind") or "") != kind:
            continue
        candidate_text = str(candidate.get("normalized_text") or "")
        if not candidate_text or not matches_related_text(candidate_text, needles):
            continue
        bbox = candidate.get("bbox")
        if isinstance(bbox, list) and len(bbox) >= 4:
            matches.append([float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3])])
    matches.sort(key=lambda item: (item[1], item[0], item[3], item[2]))
    unique: list[list[float]] = []
    seen: set[tuple[float, float, float, float]] = set()
    for bbox in matches:
        key = (bbox[0], bbox[1], bbox[2], bbox[3])
        if key in seen:
            continue
        seen.add(key)
        unique.append(bbox)
    return unique

# 为图表块补齐 caption/footnote 的显式 bbox 列表。
def enrich_media_content_bboxes(
    block_type: str,
    content_json: dict[str, Any],
    page_candidates: list[dict[str, Any]],
    aligned_media_bboxes: dict[str, list[list[float]]] | None = None
) -> dict[str, list[list[float]]]:
    """为图表块补齐 caption/footnote 的显式 bbox 列表。"""
    if block_type not in {"image", "table"} or not isinstance(content_json, dict):
        return {}
    caption_key = "table_caption" if block_type == "table" else "image_caption"
    footnote_key = "table_footnote" if block_type == "table" else "image_footnote"
    caption_bbox_key = f"{caption_key}_bboxes"
    footnote_bbox_key = f"{footnote_key}_bboxes"

    caption_bboxes = extract_media_bbox_list((aligned_media_bboxes or {}).get("caption_bboxes"))
    if not caption_bboxes:
        caption_bboxes = extract_media_bbox_list(content_json.get(caption_bbox_key))
    if not caption_bboxes:
        caption_bboxes = resolve_media_region_bboxes(page_candidates, caption_key, content_json.get(caption_key))
    footnote_bboxes = extract_media_bbox_list((aligned_media_bboxes or {}).get("footnote_bboxes"))
    if not footnote_bboxes:
        footnote_bboxes = extract_media_bbox_list(content_json.get(footnote_bbox_key))
    if not footnote_bboxes:
        footnote_bboxes = resolve_media_region_bboxes(page_candidates, footnote_key, content_json.get(footnote_key))

    if caption_bboxes:
        content_json[caption_bbox_key] = caption_bboxes
    if footnote_bboxes:
        content_json[footnote_bbox_key] = footnote_bboxes

    result: dict[str, list[list[float]]] = {}
    if caption_bboxes:
        result["caption_bboxes"] = caption_bboxes
    if footnote_bboxes:
        result["footnote_bboxes"] = footnote_bboxes
    return result


def text_match_score(source: str, target: str) -> float:
    """计算文本匹配分值。"""
    src = normalize_match_text(source)
    tgt = normalize_match_text(target)
    if not src or not tgt:
        return 0.0
    if src == tgt:
        return 1.0
    if src in tgt or tgt in src:
        overlap = min(len(src), len(tgt)) / max(len(src), len(tgt))
        return 0.72 + overlap * 0.24
    return 0.0


def resolve_layout_bbox(
    page_candidates: list[dict[str, Any]],
    text: str,
    preferred_kinds: tuple[str, ...]
) -> tuple[float, float, float, float] | None:
    """按文本在 layout 候选中解析更精确 bbox。"""
    if not text.strip() or not page_candidates:
        return None

    best: dict[str, Any] | None = None
    best_score = 0.0
    for candidate in page_candidates:
        if candidate.get("used"):
            continue
        kind = str(candidate.get("kind") or "")
        if preferred_kinds and kind not in preferred_kinds:
            continue
        score = text_match_score(text, str(candidate.get("text") or ""))
        if score <= 0:
            continue
        if preferred_kinds and kind == preferred_kinds[0]:
            score += 0.04
        if score > best_score:
            best = candidate
            best_score = score

    if best is None and preferred_kinds:
        for candidate in page_candidates:
            if candidate.get("used"):
                continue
            score = text_match_score(text, str(candidate.get("text") or ""))
            if score > best_score:
                best = candidate
                best_score = score

    if best is None or best_score < 0.74:
        return None

    best["used"] = True
    bbox = best.get("bbox")
    if isinstance(bbox, tuple) and len(bbox) == 4:
        return bbox
    return None


def build_layout_candidates(layout_payload: Any) -> dict[int, list[dict[str, Any]]]:
    """构建按页组织的 layout 文本与 bbox 候选。"""
    page_map: dict[int, list[dict[str, Any]]] = {}
    if not isinstance(layout_payload, dict):
        return page_map

    pdf_info = layout_payload.get("pdf_info")
    if not isinstance(pdf_info, list):
        return page_map

    for page_idx, page in enumerate(pdf_info):
        if not isinstance(page, dict):
            continue
        para_blocks = page.get("para_blocks")
        if not isinstance(para_blocks, list):
            continue
        candidates: list[dict[str, Any]] = []
        for para_block in para_blocks:
            if not isinstance(para_block, dict):
                continue
            para_type = str(para_block.get("type") or "")
            para_bbox = parse_bbox(para_block.get("bbox"))
            para_text = extract_layout_text(para_block)
            if para_text and any(para_bbox):
                candidates.append({
                    "text": para_text,
                    "bbox": para_bbox,
                    "kind": para_type or "unknown",
                    "used": False
                })

            if para_type == "list":
                child_blocks = para_block.get("blocks")
                if isinstance(child_blocks, list):
                    for child in child_blocks:
                        if not isinstance(child, dict):
                            continue
                        child_bbox = parse_bbox(child.get("bbox"))
                        child_text = extract_layout_text(child)
                        if not child_text or not any(child_bbox):
                            continue
                        child_type = str(child.get("type") or "text")
                        candidates.append({
                            "text": child_text,
                            "bbox": child_bbox,
                            "kind": "list_item" if child_type == "text" else child_type,
                            "used": False
                        })
        page_map[page_idx] = candidates
    return page_map


def load_raw(raw_dir: Path) -> tuple[list[list[dict[str, Any]]], dict[int, tuple[float, float]], str, dict[str, Any], Any, dict[str, Any]]:
    """读取解析结果并返回内容、页面尺寸、解析器版本、model 数据与 middle 数据。"""
    content_list_path = raw_dir / "content_list_v2.json"
    if not content_list_path.exists():
        content_list_path = raw_dir / "content_list.json"
    layout_path = raw_dir / "layout.json"
    model_path = raw_dir / "model.json"
    middle_path = raw_dir / "middle.json"
    
    if not content_list_path.exists():
        return [], {}, "", {}, [], {}
    
    parsed_blocks = read_json(content_list_path)
    parser_version = ""
    page_size_map: dict[int, tuple[float, float]] = {}
    layout_payload: dict[str, Any] = {}
    model_payload: Any = []
    middle_payload: dict[str, Any] = {}
    
    if layout_path.exists():
        layout = read_json(layout_path)
        if isinstance(layout, dict):
            layout_payload = layout
        pdf_info = layout.get("pdf_info", []) if isinstance(layout, dict) else []
        for page in pdf_info:
            idx = int(page.get("page_idx", 0))
            size = page.get("page_size", [0, 0])
            if isinstance(size, list) and len(size) == 2:
                page_size_map[idx] = (float(size[0]), float(size[1]))
        parser_version = str(layout.get("_version_name", "")) if isinstance(layout, dict) else ""

    if model_path.exists():
        model_payload = read_json(model_path)

    if middle_path.exists():
        middle_payload = read_json(middle_path)

    if not page_size_map and model_payload:
        pages = model_payload if isinstance(model_payload, list) else [model_payload]
        for page in pages:
            if not isinstance(page, dict):
                continue
            info = page.get("page_info") or {}
            idx = int(info.get("page_no", 0))
            w = float(info.get("width") or 0)
            h = float(info.get("height") or 0)
            if w > 0 and h > 0:
                page_size_map[idx] = (w, h)

    # hybrid-engine 的 model.json 没有 page_info；页面尺寸在 middle.json 的
    # pdf_info[page].page_size（原始坐标系，如 612x825）。
    if not page_size_map and isinstance(middle_payload, dict):
        for page in middle_payload.get("pdf_info") or []:
            if not isinstance(page, dict):
                continue
            try:
                idx = int(page.get("page_idx", 0))
            except (TypeError, ValueError):
                continue
            size = page.get("page_size") or []
            if not isinstance(size, (list, tuple)) or len(size) < 2:
                continue
            try:
                w, h = float(size[0] or 0), float(size[1] or 0)
            except (TypeError, ValueError):
                continue
            if w > 0 and h > 0:
                page_size_map[idx] = (w, h)

    # 校准：content_list_v2 的 bbox 可能与 model.json 的 page_info 使用不同坐标系。
    # 当 bbox 最大值远小于 page_info 报告的页面尺寸时，说明 scale 不匹配，
    # 需要用 bbox 自身的最大值反推实际页面尺寸。
    # 注意：仅当 layout.json 缺失（page_size_map 来自 model.json）时才校准。
    if not layout_payload and parsed_blocks:
        for idx, page_items in enumerate(parsed_blocks):
            page_max_x, page_max_y = 0.0, 0.0
            for item in page_items:
                bbox = item.get("bbox")
                if isinstance(bbox, list) and len(bbox) == 4:
                    page_max_x = max(page_max_x, float(bbox[2]))
                    page_max_y = max(page_max_y, float(bbox[3]))
            if idx not in page_size_map:
                # 分块合并缺失 middle.json 页面尺寸时的兜底：
                # content_list_v2 为 MinerU 3.4 1000 归一化坐标系（bbox 最大不超过 1100，
                # 且明显大于 1 以避免误判 0..1 归一化的旧格式），据此反推页面尺寸。
                if page_max_x > 1.0 and page_max_y > 1.0 and page_max_x <= 1100.0 and page_max_y <= 1100.0:
                    page_size_map[idx] = (1000.0, 1000.0)
                continue
            if page_max_x <= 0 or page_max_y <= 0:
                continue
            w, h = page_size_map[idx]
            # bbox 值域在 0~1100 内且页面尺寸明显更大：判定为 1000 归一化坐标系
            # （MinerU 3.4 自部署版 content_list_v2 的输出格式；逐页判断以兼容横排页）
            # hybrid-engine 的 page_size 来自 middle.json（如 612x825），此时
            # content_list_v2 的 bbox 最大值反而超过 page_size，同样判定为 1000 坐标系。
            if (
                page_max_x <= 1100 and page_max_y <= 1100
                and (
                    w > 1100 or h > 1100
                    or page_max_x > w * 1.05
                    or page_max_y > h * 1.05
                )
            ):
                page_size_map[idx] = (1000.0, 1000.0)
            elif page_max_y < h * 0.5:
                # 兜底：用 bbox 最大值 + 5% 边距估算
                margin_x = page_max_x * 0.05
                margin_y = page_max_y * 0.05
                page_size_map[idx] = (page_max_x + margin_x, page_max_y + margin_y)

    return parsed_blocks, page_size_map, parser_version, layout_payload, model_payload, middle_payload


# middle.json 图表子块 bbox：para_blocks 与 content_list 逐位对齐（content_list 仅页尾
# 多出 page_header/page_number/page_footer），子块 bbox 用 middle page_size 归一化到 0..1。
def _middle_media_region_map(middle_payload: Any) -> dict[int, dict[int, dict[str, Any]]]:
    """提取 middle.json 图表 caption/footnote/table_body 子块 bbox。

    返回 {page_idx: {para_index: {"caption_bboxes"/"footnote_bboxes"/"body_bbox"/"row_count"}}}，
    para_index 与 content_list 非页眉/页码块的顺序一一对应。
    """
    result: dict[int, dict[int, dict[str, Any]]] = {}
    if not isinstance(middle_payload, dict):
        return result
    for page in middle_payload.get("pdf_info") or []:
        if not isinstance(page, dict):
            continue
        try:
            page_idx = int(page.get("page_idx", 0))
        except (TypeError, ValueError):
            continue
        size = page.get("page_size") or [0, 0]
        if not isinstance(size, (list, tuple)) or len(size) < 2:
            continue
        try:
            pw, ph = float(size[0] or 0), float(size[1] or 0)
        except (TypeError, ValueError):
            continue
        if pw <= 0 or ph <= 0:
            continue
        page_map: dict[int, dict[str, Any]] = {}
        for para_index, block in enumerate(page.get("para_blocks") or []):
            if not isinstance(block, dict):
                continue
            btype = str(block.get("type") or "").strip().lower()
            if btype not in {"image", "table", "chart"}:
                continue
            caption: list[list[float]] = []
            footnote: list[list[float]] = []
            body_bbox: list[float] | None = None
            row_count: int | None = None
            for sub in block.get("blocks") or []:
                if not isinstance(sub, dict):
                    continue
                sub_type = str(sub.get("type") or "").strip().lower()
                raw_bbox = sub.get("bbox")
                if not isinstance(raw_bbox, (list, tuple)) or len(raw_bbox) < 4:
                    continue
                try:
                    unit = [
                        min(1.0, max(0.0, float(raw_bbox[0]) / pw)),
                        min(1.0, max(0.0, float(raw_bbox[1]) / ph)),
                        min(1.0, max(0.0, float(raw_bbox[2]) / pw)),
                        min(1.0, max(0.0, float(raw_bbox[3]) / ph)),
                    ]
                except (TypeError, ValueError):
                    continue
                if sub_type in ("image_caption", "table_caption", "chart_caption"):
                    caption.append(unit)
                elif sub_type in ("image_footnote", "table_footnote", "chart_footnote"):
                    footnote.append(unit)
                elif sub_type == "table_body":
                    body_bbox = unit
                    row_count = None
                    for line in sub.get("lines") or []:
                        if not isinstance(line, dict):
                            continue
                        for span in line.get("spans") or []:
                            if isinstance(span, dict) and str(span.get("type") or "").strip().lower() == "table":
                                html = str(span.get("html") or "")
                                row_count = len(re.findall(r"<tr[ >]", html, re.IGNORECASE))
                                break
                        if row_count is not None:
                            break
            entry: dict[str, Any] = {}
            if caption:
                entry["caption_bboxes"] = caption
            if footnote:
                entry["footnote_bboxes"] = footnote
            if body_bbox is not None:
                entry["body_bbox"] = body_bbox
            if row_count:
                entry["row_count"] = row_count
            if entry:
                page_map[para_index] = entry
        if page_map:
            result[page_idx] = page_map
    return result


# model.json 公式编号：display_formula 与紧随其后的 formula_number 相邻配对，
# bbox 用 page_info 尺寸归一化到 0..1，按页、按公式顺序返回。
def _model_formula_number_map(model_payload: Any) -> dict[int, list[list[float]]]:
    """提取 model.json layout_dets 中的公式编号 bbox。"""
    result: dict[int, list[list[float]]] = {}
    if not isinstance(model_payload, list):
        return result
    for page_idx, page in enumerate(model_payload):
        if isinstance(page, list):
            # hybrid-engine：每页为裸列表，条目 bbox 已归一化
            numbers: list[list[float]] = []
            pending_formula = False
            for det in page:
                if not isinstance(det, dict):
                    continue
                det_type = str(det.get("type") or det.get("label") or "").strip().lower()
                if det_type in ("display_formula", "formula", "interline_equation"):
                    pending_formula = True
                    continue
                if det_type in ("formula_number", "equation_number") and pending_formula:
                    raw_bbox = det.get("bbox")
                    if isinstance(raw_bbox, (list, tuple)) and len(raw_bbox) >= 4:
                        try:
                            numbers.append([
                                min(1.0, max(0.0, float(v)))
                                for v in raw_bbox[:4]
                            ])
                        except (TypeError, ValueError):
                            pass
                    pending_formula = False
            if numbers:
                result[page_idx] = numbers
            continue
        if not isinstance(page, dict):
            continue
        info = page.get("page_info") or {}
        try:
            pw, ph = float(info.get("width") or 0), float(info.get("height") or 0)
        except (TypeError, ValueError):
            continue
        if pw <= 0 or ph <= 0:
            continue
        dets = page.get("layout_dets") or []
        if not isinstance(dets, list):
            continue
        ordered = sorted(
            (det for det in dets if isinstance(det, dict)),
            key=lambda det: int(det.get("index") or 0),
        )
        numbers: list[list[float]] = []
        pending_formula = False
        for det in ordered:
            label = str(det.get("label") or "").strip().lower()
            if label == "display_formula":
                pending_formula = True
                continue
            if label == "formula_number" and pending_formula:
                raw_bbox = det.get("bbox")
                if isinstance(raw_bbox, (list, tuple)) and len(raw_bbox) >= 4:
                    try:
                        numbers.append([
                            min(1.0, max(0.0, float(raw_bbox[0]) / pw)),
                            min(1.0, max(0.0, float(raw_bbox[1]) / ph)),
                            min(1.0, max(0.0, float(raw_bbox[2]) / pw)),
                            min(1.0, max(0.0, float(raw_bbox[3]) / ph)),
                        ])
                    except (TypeError, ValueError):
                        pass
                pending_formula = False
        if numbers:
            result[page_idx] = numbers
    return result


_FORMULA_TAG_RE = re.compile(r"\\tag(?:\*)?\s*\{([^{}]*)\}")


def _extract_formula_tag(text: Any) -> str | None:
    """从 LaTeX 内容中提取 \\tag{...} 的编号文本。"""
    if not isinstance(text, str):
        return None
    match = _FORMULA_TAG_RE.search(text)
    if not match:
        return None
    tag = match.group(1).strip()
    return tag or None


def _strip_formula_tag(text: Any) -> str | None:
    """去掉公式末尾的 \\tag{...}，保留纯公式体。"""
    if not isinstance(text, str):
        return None
    body = _FORMULA_TAG_RE.sub("", text).strip()
    return body or None


def _middle_page_text_right_norm(
    middle_payload: Any,
    page_idx: int,
    page_width: float,
) -> float | None:
    """取 middle.json 某页正文块的最大右边距（归一化 0..1）。"""
    if not isinstance(middle_payload, dict) or page_width <= 0:
        return None
    for page in middle_payload.get("pdf_info") or []:
        if not isinstance(page, dict):
            continue
        try:
            idx = int(page.get("page_idx", page_idx))
        except (TypeError, ValueError):
            continue
        if idx != page_idx:
            continue
        right = 0.0
        for block in page.get("para_blocks") or []:
            if not isinstance(block, dict):
                continue
            block_type = str(block.get("type") or "").strip()
            if block_type not in ("text", "paragraph"):
                continue
            bbox = block.get("bbox")
            if not isinstance(bbox, (list, tuple)) or len(bbox) < 4:
                continue
            try:
                right = max(right, float(bbox[2]))
            except (TypeError, ValueError):
                continue
        if right > 0:
            return min(1.0, right / page_width)
    return None


def _derive_formula_number_bbox_map(
    parsed_blocks: Any,
    middle_payload: Any,
    page_size_map: dict[int, tuple[float, float]],
) -> dict[int, list[list[float]]]:
    """hybrid-engine 没有独立的 formula_number 检测框时，按编号字符宽度推算。

    MinerU hybrid 会把编号写进公式内容的 \\tag{...}，但 bbox 只覆盖公式本体；
    编号实际右对齐到该页正文右边距，因此用“正文右边距 - 3.5pt 内缩”作为右缘，
    再按 (编号字符数 + 2 个括号) × 6.2pt 估算宽度，垂直方向居中于公式块。
    """
    result: dict[int, list[list[float]]] = {}
    if not isinstance(parsed_blocks, list):
        return result

    orig_sizes: dict[int, tuple[float, float]] = {}
    if isinstance(middle_payload, dict):
        for page in middle_payload.get("pdf_info") or []:
            if not isinstance(page, dict):
                continue
            try:
                idx = int(page.get("page_idx", 0))
            except (TypeError, ValueError):
                continue
            size = page.get("page_size") or []
            if not isinstance(size, (list, tuple)) or len(size) < 2:
                continue
            try:
                w, h = float(size[0] or 0), float(size[1] or 0)
            except (TypeError, ValueError):
                continue
            if w > 0 and h > 0:
                orig_sizes[idx] = (w, h)

    for page_idx, page_blocks in enumerate(parsed_blocks):
        if not isinstance(page_blocks, list):
            continue
        pw, ph = page_size_map.get(page_idx, (0.0, 0.0))
        ow, oh = orig_sizes.get(page_idx, (0.0, 0.0))
        if pw <= 0 or ph <= 0 or ow <= 0 or oh <= 0:
            continue
        text_right = _middle_page_text_right_norm(middle_payload, page_idx, ow)
        if text_right is None:
            text_right = min(1.0, max(0.86, (pw - 60.0) / pw))
        else:
            text_right = max(0.0, text_right - 3.5 / ow)

        numbers: list[list[float]] = []
        for block in page_blocks:
            if not isinstance(block, dict):
                continue
            block_type = str(block.get("type") or "").strip()
            if block_type not in ("equation_interline", "equation"):
                continue
            content = block.get("content")
            math_text: Any = None
            if isinstance(content, dict):
                math_text = content.get("math_content") or content.get("text")
            if math_text is None:
                math_text = block.get("text") or block.get("math_content")
            tag = _extract_formula_tag(math_text)
            if not tag:
                continue
            bbox = block.get("bbox")
            if not isinstance(bbox, (list, tuple)) or len(bbox) < 4:
                continue
            try:
                ey0, ey1 = (
                    float(bbox[1]),
                    float(bbox[3]),
                )
            except (TypeError, ValueError):
                continue
            ey0_n = min(1.0, max(0.0, ey0 / ph))
            ey1_n = min(1.0, max(0.0, ey1 / ph))

            # 显示为 (6.4.2-1)：编号两侧还有一对括号
            width_n = ((len(tag) + 2) * 6.2) / ow
            right_n = text_right
            left_n = max(0.0, right_n - width_n)
            center_y_n = (ey0_n + ey1_n) / 2.0
            height_n = min(13.0 / oh, ey1_n - ey0_n)
            numbers.append([
                min(1.0, left_n),
                min(1.0, max(0.0, center_y_n - height_n / 2.0)),
                min(1.0, right_n),
                min(1.0, max(0.0, center_y_n + height_n / 2.0)),
            ])
        if numbers:
            result[page_idx] = numbers
    return result


def _model_type_recognition_map(model_payload: Any) -> dict[int, list[tuple[str, float | None, list[float]]]]:
    """从 model.json 提取每页 layout_dets 的 (label, score, 归一化 bbox)。

    bbox 按 page_info 的 width/height 归一化到 0..1，与节点 bbox 坐标系一致。
    score 非数值时保留 None（仅该候选不可用于匹配），label/bbox 缺失的候选跳过。
    hybrid-engine 的 model.json 是裸列表，条目自带 0..1 bbox，直接透传。
    """
    result: dict[int, list[tuple[str, float | None, list[float]]]] = {}
    pages = model_payload if isinstance(model_payload, list) else [model_payload]
    for page_idx, page in enumerate(pages):
        if isinstance(page, list):
            # hybrid-engine：每页为裸列表，条目 bbox 已归一化，score 通常缺失
            items: list[tuple[str, float | None, list[float]]] = []
            for det in page:
                if not isinstance(det, dict):
                    continue
                label = str(det.get("type") or det.get("label") or "").strip()
                raw_bbox = det.get("bbox")
                if not label or not isinstance(raw_bbox, (list, tuple)) or len(raw_bbox) < 4:
                    continue
                try:
                    bbox_norm = [
                        min(1.0, max(0.0, float(raw_bbox[0]))),
                        min(1.0, max(0.0, float(raw_bbox[1]))),
                        min(1.0, max(0.0, float(raw_bbox[2]))),
                        min(1.0, max(0.0, float(raw_bbox[3]))),
                    ]
                except (TypeError, ValueError):
                    continue
                score = det.get("score")
                items.append((label, float(score) if isinstance(score, (int, float)) else None, bbox_norm))
            if items:
                result[page_idx] = items
            continue
        if not isinstance(page, dict):
            continue
        info = page.get("page_info") or {}
        try:
            page_idx = int(info.get("page_no", 0))
            pw = float(info.get("width") or 0)
            ph = float(info.get("height") or 0)
        except (TypeError, ValueError):
            continue
        if pw <= 0 or ph <= 0:
            continue
        items: list[tuple[str, float | None, list[float]]] = []
        for det in page.get("layout_dets") or []:
            if not isinstance(det, dict):
                continue
            label = str(det.get("label") or "").strip()
            raw_bbox = det.get("bbox")
            if not label or not isinstance(raw_bbox, (list, tuple)) or len(raw_bbox) < 4:
                continue
            try:
                bbox_norm = [
                    min(1.0, max(0.0, float(raw_bbox[0]) / pw)),
                    min(1.0, max(0.0, float(raw_bbox[1]) / ph)),
                    min(1.0, max(0.0, float(raw_bbox[2]) / pw)),
                    min(1.0, max(0.0, float(raw_bbox[3]) / ph)),
                ]
            except (TypeError, ValueError):
                continue
            score = det.get("score")
            if score is None:
                continue
            items.append((label, float(score) if isinstance(score, (int, float)) else None, bbox_norm))
        if items:
            result[page_idx] = items
    return result


def _middle_text_recognition_scores(middle_payload: Any) -> dict[int, list[float | None]]:
    """从 middle.json 按页提取 para_blocks 的文本识别置信度。

    para_blocks 与 content_list 非页眉/页码块逐位对齐（solo_engine 既有假设，
    见 _middle_media_region_map 的 para_index 用法）。每个块取 lines/spans 中
    score 的最小值；无 span 的块（公式/图片/表格）记 None。
    """
    result: dict[int, list[float | None]] = {}
    if not isinstance(middle_payload, dict):
        return result
    for page in middle_payload.get("pdf_info") or []:
        if not isinstance(page, dict):
            continue
        page_idx = int(page.get("page_idx") or 0)
        scores: list[float | None] = []
        for block in page.get("para_blocks") or []:
            if not isinstance(block, dict):
                scores.append(None)
                continue
            span_scores = [
                s.get("score")
                for line in block.get("lines") or []
                if isinstance(line, dict)
                for s in line.get("spans") or []
                if isinstance(s, dict) and isinstance(s.get("score"), (int, float))
            ]
            scores.append(min(span_scores) if span_scores else None)
        result[page_idx] = scores
    return result


def _nearest_type_score(
    page_items: list[tuple[str, float | None, list[float]]],
    nx1: float | None,
    ny1: float | None,
    nx2: float | None,
    ny2: float | None,
    tol: float = 0.05,
) -> float | None:
    """在页内 layout_dets 候选中找与节点 bbox 中心最近的 score（归一化坐标）。

    中心距离超过 tol 视为未匹配；score 为 None 的候选跳过。实测公式节点
    还原后中心距离 < 0.005，tol=0.05 足够宽松且能挡住串到相邻块。
    """
    if not page_items or nx1 is None or ny1 is None or nx2 is None or ny2 is None:
        return None
    cx = (nx1 + nx2) / 2.0
    cy = (ny1 + ny2) / 2.0
    best: float | None = None
    best_d: float | None = None
    for _label, score, bbox in page_items:
        if score is None:
            continue
        bcx = (bbox[0] + bbox[2]) / 2.0
        bcy = (bbox[1] + bbox[3]) / 2.0
        d = (cx - bcx) ** 2 + (cy - bcy) ** 2
        if best_d is None or d < best_d:
            best_d = d
            best = score
    if best_d is not None and best_d <= tol * tol:
        return best
    return None


_NATIVE_TEXT_DET_LABELS = frozenset({
    "text", "title", "doc_title", "paragraph", "paragraph_title", "list",
    "index", "reference", "header", "footer", "page_number",
    "image_caption", "image_footnote", "table_caption", "table_footnote",
})
_OCR_DET_LABELS = frozenset({"ocr_text", "ocr", "ocr_title", "ocr_paragraph"})


def _nearest_type_det(
    page_items: list[tuple[str, float | None, list[float]]],
    nx1: float | None,
    ny1: float | None,
    nx2: float | None,
    ny2: float | None,
    tol: float = 0.05,
) -> tuple[str, float | None] | None:
    """返回最近 layout_dets 的 (label, score)；不跳过 score=None 的候选。

    label 用于 IR 语义的 source 判定（native/ocr/formula/table/image），
    score 用于 confidence；中心距离超过 tol 视为未匹配。
    """
    if not page_items or nx1 is None or ny1 is None or nx2 is None or ny2 is None:
        return None
    cx = (nx1 + nx2) / 2.0
    cy = (ny1 + ny2) / 2.0
    best_label: str | None = None
    best_score: float | None = None
    best_d: float | None = None
    for label, score, bbox in page_items:
        bcx = (bbox[0] + bbox[2]) / 2.0
        bcy = (bbox[1] + bbox[3]) / 2.0
        d = (cx - bcx) ** 2 + (cy - bcy) ** 2
        if best_d is None or d < best_d:
            best_d = d
            best_label = label
            best_score = score
    if best_d is not None and best_d <= tol * tol and best_label is not None:
        return best_label, best_score
    return None


def resolve_node_source_confidence(
    block_type: str,
    det_label: str | None,
    det_score: float | None,
) -> tuple[str | None, float | None]:
    """按 model.json 最近 det 标签与块类型解析 IR 语义的 (source, confidence)。

    - text 类标签 → source=native（以 'text' 表达），confidence=1.0
    - ocr_text 类标签 → source=ocr，confidence=对应识别分数
    - inline_formula/equation → source=formula，confidence=对应分数或 1.0
    - table → source=table，confidence=1.0；image/figure → confidence=1.0
    - 无 det 匹配时按块类型兜底；普通文本兜底为 native/1.0
    """
    label = (det_label or "").strip().lower()
    if label:
        if label in _NATIVE_TEXT_DET_LABELS:
            return "text", 1.0
        if label in _OCR_DET_LABELS or "ocr" in label:
            return "ocr", det_score if isinstance(det_score, (int, float)) else None
        if "formula" in label or "equation" in label:
            return "formula", det_score if isinstance(det_score, (int, float)) else 1.0
        if "table" in label:
            return "table", 1.0
        if label in ("image", "figure", "chart"):
            return None, 1.0
    bt = (block_type or "").strip().lower()
    if bt == "table":
        return "table", 1.0
    if bt in ("equation_interline", "formula"):
        return "formula", 1.0
    if bt in ("image", "figure"):
        return None, 1.0
    return "text", 1.0


def infer_title_level(text: str, raw_level: Any) -> tuple[int | None, float, str]:
    """用规则与原始level推断标题级别。"""
    txt = (text or "").strip()
    m = re.match(r"^(\d+(?:\.\d+)*)", txt)
    if m:
        level = m.group(1).count(".") + 1
        if level >= 1:
            return level, 0.95, "rule"
    if isinstance(raw_level, int) and raw_level >= 1:
        return raw_level, 0.6, "raw"
    return None, 0.0, "none"


def extract_struct_number(text: str) -> str | None:
    """提取结构编号或附录编号锚点。"""
    txt = (text or "").strip()
    if not txt:
        return None
    m = re.match(r"^(\d+(?:\.\d+)*)", txt)
    if m:
        return m.group(1)
    m2 = re.match(r"^(附录[A-Z])", txt)
    if m2:
        return m2.group(1)
    return None


def infer_struct_level(text: str) -> int | None:
    """从结构编号提取无限深度层级。"""
    struct_no = extract_struct_number(text)
    if not struct_no:
        return None
    if struct_no.startswith("附录"):
        return 1
    return struct_no.count(".") + 1


def should_treat_as_struct_heading(block_type: str, text: str, is_toc_row: bool, is_toc_page: bool) -> bool:
    """判断是否把非title块按结构标题处理。"""
    if is_toc_row or is_toc_page:
        return False
    if block_type not in ("paragraph", "list"):
        return False
    return infer_struct_level(text) is not None


# 短行标题提升：MinerU 会把"独立单行短文本"输出成 paragraph——报纸栏目名/文章标题、
# 小节名、图注式短语都常落在这一档，而 GT 把它们标成 title（200 页实测：106 个漏检 title
# 里 93 个的落点就是 paragraph，其中 70 个文本本身是对的）。
#
# 判据只用几何 + 长度。文本形态规则（编号 / 结尾冒号 / 英文短行 / 【】）逐条实测精确率只有
# 18–32%，加了反而净亏（块召回 −2.5pp）——**不要把它们加回来**；"高度 ≤1.5% 页高 且 ≤24 字"
# 是唯一净收益为正的档（200 页实测 Δ 块召回 +0.761pp、title 命中 404→437）。
_SHORT_HEADING_MAX_HEIGHT = 0.015
_SHORT_HEADING_MAX_CHARS = 24
_SHORT_HEADING_SENT_TAIL = re.compile(r"[。；;，,、.]\s*$")
_SHORT_HEADING_NUMERIC_ONLY = re.compile(r"^[\d\s.,:;%/()\-–—]+$")
# 署名（本报记者 肖力伟 / BY ANDREA PETERSEN / 吕羡林摄）与项目符号项（▶ Canned peaches）
# 不是标题，不排除会把它们的 text_block 召回打掉（实测 −12 → −6）。
_SHORT_HEADING_BYLINE = re.compile(
    r"(本报记者|通讯员|摄影|供图|图/文|摄$|^[Bb][Yy]\b|Staff Writer|Special to)"
)
_SHORT_HEADING_BULLET = re.compile(r"^[\-•·▪■▶►●○>→]\s*")
# 书后索引条目（"market share, 248, 260"）——GT 只在索引页把字母标成 title，条目不是。
_SHORT_HEADING_INDEX_ENTRY = re.compile(r",\s*\d{1,4}(\s*,\s*\d{1,4})*\s*$")
# 报头日期行与页面联系方式（"2010年12月16日 星期四" / "电话：0510-85187583"）是版式信息。
_SHORT_HEADING_DATE = re.compile(r"^\d{4}\s*年\s*\d{1,2}\s*月")
_SHORT_HEADING_CONTACT = re.compile(r"^(电话|传真|地址|邮编|邮箱|网址|Email|Tel|Fax)\s*[:：]")
# 句中标点（"各行各业广泛评。市委评选表彰了…"）说明这是被切短的句子，不是标题；
# 破折号引导（"——交通运输部部长 李盛霖"）与转版标记（"（上接第一版）"）是接续标记。
_SHORT_HEADING_SENTENCE = re.compile(r"[。；;]")
_SHORT_HEADING_CONTINUATION = re.compile(r"^(—{2,}|（?\s*上接|下转|接第)")


def is_short_standalone_heading(block_type: str, text: str, row: dict[str, Any]) -> bool:
    """独立单行短文本是否提升为 title（口径见上方常量注释的 200 页实测）。"""
    if block_type != "paragraph":
        return False
    txt = (text or "").strip()
    if not txt or len(txt) > _SHORT_HEADING_MAX_CHARS:
        return False
    if _SHORT_HEADING_SENT_TAIL.search(txt) or _SHORT_HEADING_NUMERIC_ONLY.match(txt):
        return False
    if _SHORT_HEADING_BYLINE.search(txt) or _SHORT_HEADING_BULLET.match(txt):
        return False
    if _SHORT_HEADING_INDEX_ENTRY.search(txt):
        return False
    if _SHORT_HEADING_DATE.match(txt) or _SHORT_HEADING_CONTACT.match(txt):
        return False
    if _SHORT_HEADING_SENTENCE.search(txt) or _SHORT_HEADING_CONTINUATION.match(txt):
        return False
    box = media_row_bbox_norm(row)
    if box is None:
        return False
    return (box[3] - box[1]) <= _SHORT_HEADING_MAX_HEIGHT


def is_equation_explain_continuation(text: str) -> bool:
    """?????????????"""
    txt = (text or "").strip()
    if not txt:
        return False
    if re.match(r"^\d+(?:\.\d+)*", txt):
        return False
    # ?? MinerU LaTeX ???\pmb { \ t } _ { 1 } -> t_1?K _ { t } -> K_t?
    # ?????????????????6.2.8 ? K_t/t_1/t_2/t_3 ????
    compact = re.sub(r"\\[A-Za-z]+\s*\{\s*\\?\s*([^{}]*?)\s*\}", r"\1", txt)
    compact = re.sub(r"\s*\{\s*([^{}]*?)\s*\}", r"\1", compact)
    compact = re.sub(r"\s+", "", compact)
    if compact.startswith(("\u5f0f\u4e2d", "\u5176\u4e2d", "\u6ce8")):
        return True
    if re.match(r"^[\u2022\u00b7][A-Za-z\u0391-\u03a9\u03b1-\u03c9][A-Za-z0-9_{}()\\\-^/.']*(?:[\u2014\uff0d\u2013\u4e00=:\uff1a])", compact):
        return True
    if re.match(r"^[A-Za-z\u0391-\u03a9\u03b1-\u03c9][A-Za-z0-9_{}()\\\-^/.']*(?:[\u2014\uff0d\u2013\u4e00=:\uff1a])", compact):
        return True
    return re.match(r"^[A-Za-z\u0391-\u03a9\u03b1-\u03c9][A-Za-z0-9_{}()\\\-^/.']*[\u4e00-\u9fff(\uff08]", compact) is not None



def find_recent_equation_uid(rows: list[Any], idx: int, max_back: int = 8) -> str | None:
    """回溯最近可作为说明父级的公式块。"""
    current = rows[idx]
    page_idx = current["page_idx"]
    for j in range(idx - 1, max(-1, idx - max_back), -1):
        prev = rows[j]
        if prev["page_idx"] != page_idx:
            break
        prev_type = prev["block_type"]
        if prev_type == "equation_interline":
            return prev["block_uid"]
        if prev_type in ("title", "table", "image", "page_header", "page_number"):
            break
    return None


def derive_explain_target(rows: list[Any], idx: int) -> tuple[str | None, str | None, float, str]:
    """为说明性段落回溯关联公式或图表目标。"""
    current = rows[idx]
    if current["block_type"] not in ("paragraph", "list"):
        return None, None, 0.0, "none"
    txt = (current["plain_text"] or "").strip()
    if not txt:
        return None, None, 0.0, "none"
    trigger = txt.startswith("式中") or txt.startswith("其中") or txt.startswith("注") or is_equation_explain_continuation(txt)
    if not trigger:
        return None, None, 0.0, "none"
    recent_equation_uid = find_recent_equation_uid(rows, idx)
    if recent_equation_uid:
        return recent_equation_uid, "equation", 0.85 if txt.startswith(("式中", "其中", "注")) else 0.8, "rule"
    page_idx = current["page_idx"]
    for j in range(idx - 1, max(-1, idx - 8), -1):
        prev = rows[j]
        if prev["page_idx"] != page_idx:
            break
        t = prev["block_type"]
        if t in ("equation_interline", "table", "image"):
            return prev["block_uid"], t.replace("_interline", ""), 0.85, "rule"
    return None, None, 0.2, "rule"


def detect_toc_row_ids(rows: list[Any]) -> set[int]:
    """检测目录页并返回目录相关行ID集合。"""
    def is_toc_marker(text: str) -> bool:
        """判断是否目录页标记文本。"""
        compact = re.sub(r"\s+", "", text)
        return compact in {"目录", "目次"}

    def is_toc_item(text: str) -> bool:
        """判断文本是否目录条目样式。"""
        compact = re.sub(r"\s+", "", text)
        if not compact:
            return False
        if is_toc_marker(compact):
            return True
        has_leader = ("……" in compact) or ("..." in compact) or ("…" in compact)
        has_page_tail = re.search(r"(?:\(|（)?\d{1,4}(?:\)|）)?$", compact) is not None
        if not has_page_tail:
            return False
        starts_like_heading = re.match(r"^(附录[A-Z]|附录|引用标准名录|条文说明|\d+(?:[.\-]\d+)*)", compact) is not None
        if starts_like_heading:
            return True
        return has_leader and len(compact) >= 8

    candidate_types = {"title", "list", "paragraph"}
    pages: dict[int, list[Any]] = {}
    marker_pages: set[int] = set()
    for row in rows:
        page_idx = int(row["page_idx"])
        pages.setdefault(page_idx, []).append(row)
        text = (row["plain_text"] or "").strip()
        if text and is_toc_marker(text):
            marker_pages.add(page_idx)
    if not marker_pages:
        return set()
    page_order = sorted(pages.keys())
    first_marker = min(marker_pages)
    toc_pages: set[int] = set(marker_pages)
    collecting = False
    for page_idx in page_order:
        if page_idx < first_marker:
            continue
        rows_in_page = pages.get(page_idx, [])
        text_rows = [r for r in rows_in_page if r["block_type"] in candidate_types]
        toc_like = 0
        toc_entry_count = 0
        for r in text_rows:
            text = (r["plain_text"] or "").strip()
            if text and is_toc_item(text):
                toc_like += 1
            # MinerU 可能把整页目录合并成单个多行段落，按行再计一次条目数
            for line in text.splitlines():
                line = line.strip()
                if line and is_toc_item(line):
                    toc_entry_count += 1
        page_is_toc_like = False
        if text_rows:
            ratio = toc_like / float(len(text_rows))
            page_is_toc_like = (
                toc_like >= 2
                or (len(text_rows) >= 2 and ratio >= 0.45)
                or toc_entry_count >= 2
            )
        if page_idx in marker_pages:
            collecting = True
            toc_pages.add(page_idx)
            continue
        if collecting:
            if page_is_toc_like:
                toc_pages.add(page_idx)
            else:
                break
    result: set[int] = set()
    for page_idx in sorted(toc_pages):
        for row in pages.get(page_idx, []):
            if row["block_type"] not in candidate_types:
                continue
            text = (row["plain_text"] or "").strip()
            if not text:
                continue
            result.add(int(row["id"]))
    return result


_AUX_BLOCK_TYPES = {"page_header", "page_footer", "page_number", "header", "footer"}
# solo 兜底续文对（空块对 _is_empty_continuation_pair / 碎片对 _is_fragment_continuation_pair）
# 的候选类型——**故意不含 `list`**，与 injector 的 ROW_TEXT_TYPES（含 list）有意分歧：
# 这两个兜底合并把结果写进 paragraph_content（见跨页合并 pass 的 content_json 写入），
# 若命中 list 块会绕过其 list_items 结构——与 popo_block_merger flatten 同一课。
# 且「空块/碎片」现象至今只在段落上观测到，列表装配无此类残留证据，维持现状
# （排查记录 docs/plan-popo-type-vocabulary.md §1.2 ②③）。
# text/list_item 是历史别名（生产行 list_item=0 / text=0），仅为兼容历史产物保留。
_CONT_TEXT_BLOCK_TYPES = {"paragraph", "text", "list_item"}
_TERMINAL_PUNCT = set("。！？；;!?）】」』》\"”’)].")
_HEADING_NUMBER_RE = re.compile(r"^\d+(?:\.\d+)*\s*")
_HEADING_MARKER_PREFIXES = ("第", "附录", "附", "目", "表", "图")
_MAX_FRAGMENT_LEN = 10


def _middle_block_text(block: dict[str, Any]) -> str:
    """提取 middle.json preproc 块的纯文本（lines -> spans -> content）。"""
    parts: list[str] = []
    for line in block.get("lines") or []:
        if not isinstance(line, dict):
            continue
        for span in line.get("spans") or []:
            if isinstance(span, dict):
                parts.append(str(span.get("content") or ""))
    return "".join(parts)


def _page_last_text_ends_cut(middle_payload: Any, page_idx: int) -> bool | None:
    """判断 middle.json 中某页最后一个正文块是否断在句中（无句末标点）。

    MinerU 段落装配跨页合并文本时，会把续页行并入首页块，导致 content_list
    里首页块文本完整、续页留下空块。middle.json 的 preproc_blocks 仍保留逐页
    行级文本，因此“页末文本未以句末标点结束”是续文存在的强证据。
    """
    if not isinstance(middle_payload, dict):
        return None
    pages = middle_payload.get("pdf_info")
    if not isinstance(pages, list) or not (0 <= page_idx < len(pages)):
        return None
    page = pages[page_idx]
    if not isinstance(page, dict):
        return None
    text_blocks: list[str] = []
    for block in page.get("preproc_blocks") or []:
        if not isinstance(block, dict):
            continue
        block_type = str(block.get("type") or "").strip().lower()
        if block_type in _AUX_BLOCK_TYPES:
            continue
        text = _middle_block_text(block).strip()
        if text:
            text_blocks.append(text)
    if not text_blocks:
        return None
    last_text = text_blocks[-1]
    return bool(last_text) and last_text[-1] not in _TERMINAL_PUNCT


def _row_norm_bbox(row: dict[str, Any]) -> tuple[float, float, float, float] | None:
    """按行内 page_width/page_height 归一化 bbox（与节点 bbox 逻辑一致）。"""
    page_width = float(row.get("page_width") or 0.0)
    page_height = float(row.get("page_height") or 0.0)
    ax1 = float(row.get("bbox_abs_x1") or 0.0)
    ay1 = float(row.get("bbox_abs_y1") or 0.0)
    ax2 = float(row.get("bbox_abs_x2") or 0.0)
    ay2 = float(row.get("bbox_abs_y2") or 0.0)
    if page_width > 0 and page_height > 0 and (ax2 > page_width * 1.2 or ay2 > page_height * 1.2):
        return (ax1 / 1000.0, ay1 / 1000.0, ax2 / 1000.0, ay2 / 1000.0)
    if page_width > 0 and page_height > 0:
        return (ax1 / page_width, ay1 / page_height, ax2 / page_width, ay2 / page_height)
    return None


def _is_empty_continuation_pair(
    source: dict[str, Any],
    target: dict[str, Any],
    middle_payload: Any,
    source_page: int,
) -> bool:
    """上一页末段 + 下一页首空块是否构成 MinerU 跨页段落续文对。"""
    if str(source.get("block_type") or "") not in _CONT_TEXT_BLOCK_TYPES:
        return False
    if str(target.get("block_type") or "") not in _CONT_TEXT_BLOCK_TYPES:
        return False
    if not (source.get("plain_text") or "").strip():
        return False
    if (target.get("plain_text") or "").strip():
        return False
    if source.get("page_bboxes") or source.get("merged_from") or source.get("contd_target_id") or source.get("table_merge_id"):
        return False
    src_bbox = _row_norm_bbox(source)
    tgt_bbox = _row_norm_bbox(target)
    if not src_bbox or not tgt_bbox:
        return False
    _, _, _, src_y2 = src_bbox
    _, tgt_y1, _, _ = tgt_bbox
    # 上一页末段应位于页底，下一页续块应位于页首
    if src_y2 < 0.80 or tgt_y1 > 0.35:
        return False
    cut_evidence = _page_last_text_ends_cut(middle_payload, source_page)
    # 必须有 middle.json 的断句证据才合并，避免误并正常的页底段落 + 页首空块
    return cut_evidence is True


def _suffix_cut_index(raw: str, suffix_key: str) -> int | None:
    """raw 忽略空白后以 suffix_key 结尾时，返回 raw 中该后缀的起始下标（否则 None）。

    suffix_key 需已去空白；raw 侧逐字符比对并跳过空白，故"结尾"判定不受空格/换行影响。
    """
    if not suffix_key:
        return None
    i, j = len(raw) - 1, len(suffix_key) - 1
    while j >= 0 and i >= 0:
        ch = raw[i]
        if ch.isspace():
            i -= 1
            continue
        if ch != suffix_key[j]:
            return None
        i -= 1
        j -= 1
    return i + 1 if j < 0 else None


_REATTACH_MIN_TEXT = 8
_REATTACH_MIN_REMAIN = 8
# 页边饰：不属于正文流，跨页找承载块时可以跳过（_AUX_BLOCK_TYPES 另加脚注，避免两处清单漂移）
_PAGE_FURNITURE_TYPES = _AUX_BLOCK_TYPES | {"page_footnote"}


def _prev_page_flow_tail(prev_rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    """上一页正文流最后一个非空 paragraph（跳过页边饰与空块，遇其它块型即停）。

    跨页续接的承载块必然是上一页**最后一段正文**；页脚/页码之类只是版式尾巴，
    不是"最后一段"，所以要跳过；而一遇到表格/图片/公式/标题就说明承载块不在这一页了，
    宁可返回 None 也不越过它们去凑一个后缀（实测越界命中的多是模板套话的巧合）。
    """
    for row in reversed(prev_rows):
        btype = str(row.get("block_type") or "")
        if btype in _PAGE_FURNITURE_TYPES or not (row.get("plain_text") or "").strip():
            continue
        return row if btype == "paragraph" else None
    return None


def _page_has_flow_text_above(page_rows: list[dict[str, Any]], idx: int) -> bool:
    """该行上方是否已有非空正文段落（有则不可能是页首续接）。"""
    return any(
        str(row.get("block_type") or "") == "paragraph" and (row.get("plain_text") or "").strip()
        for row in page_rows[:idx]
    )


def _preproc_text_for_row(row: dict[str, Any], middle_payload: Any) -> str:
    """按 bbox 从 middle.json 的 preproc_blocks 取该行对应区域的文本（取最长命中）。"""
    if not isinstance(middle_payload, dict):
        return ""
    pages = middle_payload.get("pdf_info")
    page_idx = int(row.get("page_idx") or 0)
    if not isinstance(pages, list) or not (0 <= page_idx < len(pages)):
        return ""
    page = pages[page_idx]
    if not isinstance(page, dict):
        return ""
    bbox = _row_norm_bbox(row)
    if bbox is None:
        return ""
    size = page.get("page_size") or [row.get("page_width"), row.get("page_height")]
    try:
        pw, ph = float(size[0]), float(size[1])
    except (TypeError, ValueError, IndexError):
        return ""
    if pw <= 0 or ph <= 0:
        return ""
    px = (bbox[0] * pw, bbox[1] * ph, bbox[2] * pw, bbox[3] * ph)
    tol = max(8.0, pw * 0.01)
    best = ""
    for block in page.get("preproc_blocks") or []:
        if not isinstance(block, dict):
            continue
        if str(block.get("type") or "").strip().lower() in _AUX_BLOCK_TYPES:
            continue
        bb = block.get("bbox")
        if not (isinstance(bb, (list, tuple)) and len(bb) == 4):
            continue
        try:
            if not all(abs(float(bb[k]) - px[k]) <= tol for k in range(4)):
                continue
        except (TypeError, ValueError):
            continue
        text = _middle_block_text(block).strip()
        if len(text) > len(best):
            best = text
    return best


def _reattach_merged_continuation_text(rows: list[dict[str, Any]], middle_payload: Any) -> int:
    """把被并进前一块的续接文本重新归属给空的续接块；返回处理块数。

    现象（2026-09-19，200 页实测 121 例）：MinerU 的段落装配会把续接段落并入前一块的
    文本，但在 content_list_v2 里仍留下一个 **bbox 正确、content 为空** 的 paragraph。
    结果是前一块（bbox 只覆盖它自己那块版面）的文本里混进了相邻区域的内容——实测承载块
    105/105 都是同页紧邻的前一个 paragraph，且被并文本是它的**结尾后缀**（104 例可干净
    切分）。不处理的话有两个后果：① 该块文本与其 bbox 不一致，检索命中后引用高亮落在
    错区域；② 空块与 GT 对齐时文本相似度恒为 0。

    修法：从承载块尾部摘掉这段文本、写回空块——两边都不重复，且 bbox 与文本重新一致。
    ceil 之外的形态（文本不在结尾、找不到承载块、preproc 也无文本）一律不动，
    宁可保留现状也不制造重复文本。

    承载块位置有两档：先找同页紧邻的前一个 paragraph（2026-09-19 首版），找不到再找
    上一页最后一段正文（2026-09-20 放宽，见 `_prev_page_flow_tail` 的守卫说明）。
    生产库 lib-b07ed174 实测：跨页才是主流形态，620 个空块里 167 个的文本落在上一页末段，
    只修同页会漏掉其中七成。
    """
    if not isinstance(middle_payload, dict):
        return 0
    by_page: dict[int, list[dict[str, Any]]] = {}
    for row in rows:
        by_page.setdefault(int(row.get("page_idx") or 0), []).append(row)

    reattached = 0
    cut_evidence_cache: dict[int, bool | None] = {}
    for page_idx, page_rows in by_page.items():
        for idx, row in enumerate(page_rows):
            if str(row.get("block_type") or "") != "paragraph":
                continue
            if (row.get("plain_text") or "").strip():
                continue
            text = _preproc_text_for_row(row, middle_payload)
            key = re.sub(r"\s+", "", text)
            if len(key) < _REATTACH_MIN_TEXT:
                continue
            host = None
            for back in range(idx - 1, -1, -1):
                cand = page_rows[back]
                if str(cand.get("block_type") or "") != "paragraph":
                    break
                if (cand.get("plain_text") or "").strip():
                    host = cand
                    break
            if host is None:
                # 跨页续接：承载块是上一页最后一段正文。两个附加证据缺一不可——
                # 上一页末文本断在句中（middle.json 独立证据，与本页 bbox 无关），
                # 且本行上方没有任何正文段落（真·页首）。
                if _page_has_flow_text_above(page_rows, idx):
                    continue
                prev_page = page_idx - 1
                if prev_page not in cut_evidence_cache:
                    cut_evidence_cache[prev_page] = _page_last_text_ends_cut(middle_payload, prev_page)
                if cut_evidence_cache[prev_page] is not True:
                    continue
                host = _prev_page_flow_tail(by_page.get(prev_page) or [])
                if host is None:
                    continue
            raw = str(host.get("plain_text") or "")
            cut = _suffix_cut_index(raw, key)
            if cut is None:
                continue
            remain = re.sub(r"\s+", "", raw[:cut])
            if len(remain) < _REATTACH_MIN_REMAIN:
                continue
            host["plain_text"] = raw[:cut].rstrip()
            row["plain_text"] = text
            reattached += 1
    return reattached


def _looks_like_heading(text: str) -> bool:
    """判断短文本是否更像真实标题而非续文碎片。"""
    compact = re.sub(r"\s+", "", text)
    if not compact:
        return True
    if _HEADING_NUMBER_RE.match(compact):
        return True
    return compact.startswith(_HEADING_MARKER_PREFIXES)


def _is_fragment_continuation_pair(
    source: dict[str, Any],
    target: dict[str, Any],
    middle_payload: Any,
    source_page: int,
) -> bool:
    """上一页末段 + 下一页页首短碎片（如被误判为 title 的“料；”）是否构成续文对。"""
    if str(source.get("block_type") or "") not in _CONT_TEXT_BLOCK_TYPES:
        return False
    target_type = str(target.get("block_type") or "").strip().lower()
    if target_type not in {"paragraph", "text", "list_item", "title"}:
        return False
    source_text = (source.get("plain_text") or "").strip()
    target_text = (target.get("plain_text") or "").strip()
    if not source_text or not target_text:
        return False
    if source_text[-1] in _TERMINAL_PUNCT:
        return False
    if len(target_text) > _MAX_FRAGMENT_LEN:
        return False
    if _looks_like_heading(target_text):
        return False
    if target_text[-1] not in _TERMINAL_PUNCT and (source_text + target_text)[-1] not in _TERMINAL_PUNCT:
        return False
    if source.get("page_bboxes") or source.get("merged_from") or source.get("contd_target_id") or source.get("table_merge_id"):
        return False
    src_bbox = _row_norm_bbox(source)
    tgt_bbox = _row_norm_bbox(target)
    if not src_bbox or not tgt_bbox:
        return False
    _, _, _, src_y2 = src_bbox
    _, tgt_y1, _, tgt_y2 = tgt_bbox
    # 上一页末段位于页底、下一页碎片位于页首且高度很小
    if src_y2 < 0.80 or tgt_y1 > 0.35 or tgt_y2 - tgt_y1 > 0.20:
        return False
    cut_evidence = _page_last_text_ends_cut(middle_payload, source_page)
    return cut_evidence is True


def _merge_mineru_continuation_rows(
    rows: list[dict[str, Any]],
    middle_payload: Any,
) -> int:
    """把 MinerU 跨页段落装配遗留的续页残块并入上一页末段。

    两类现象：
    1. 文本被并入首页块，续页只剩空块（无 page_bboxes，前端高亮只覆盖首页）；
    2. 续页残留短碎片（如被误判为 title 的“料；”），文本与首页块分离。
    此处为首页段补充 page_bboxes、合并碎片文本并移除续页残块。
    """
    rows_by_page: dict[int, list[dict[str, Any]]] = {}
    for row in rows:
        rows_by_page.setdefault(int(row.get("page_idx") or 0), []).append(row)

    source_by_uid: dict[str, dict[str, Any]] = {}
    removed_uids: set[str] = set()

    for page_idx in sorted(rows_by_page):
        page_rows = rows_by_page[page_idx]
        content_rows = [row for row in page_rows if str(row.get("block_type") or "") not in _AUX_BLOCK_TYPES]
        if not content_rows:
            continue
        source = content_rows[-1]
        next_rows = rows_by_page.get(page_idx + 1)
        if not next_rows:
            continue
        next_content = [row for row in next_rows if str(row.get("block_type") or "") not in _AUX_BLOCK_TYPES]
        if not next_content:
            continue
        target = next_content[0]
        is_empty_pair = _is_empty_continuation_pair(source, target, middle_payload, page_idx)
        is_fragment_pair = _is_fragment_continuation_pair(source, target, middle_payload, page_idx)
        if not is_empty_pair and not is_fragment_pair:
            continue
        src_bbox = _row_norm_bbox(source)
        tgt_bbox = _row_norm_bbox(target)
        if not src_bbox or not tgt_bbox:
            continue
        source["page_bboxes"] = [
            {
                "page_idx": page_idx,
                "bbox": [float(v) for v in src_bbox],
            },
            {
                "page_idx": page_idx + 1,
                "bbox": [float(v) for v in tgt_bbox],
            },
        ]
        if is_fragment_pair:
            fragment_text = (target.get("plain_text") or "").strip()
            if fragment_text:
                source["plain_text"] = (source.get("plain_text") or "") + fragment_text
                source_cj = source.get("content_json")
                if isinstance(source_cj, dict):
                    paragraph_content = source_cj.get("paragraph_content")
                    if isinstance(paragraph_content, list) and paragraph_content:
                        first = paragraph_content[0]
                        if isinstance(first, dict) and "content" in first:
                            first["content"] = str(first.get("content") or "") + fragment_text
                    elif not paragraph_content:
                        source_cj["paragraph_content"] = [
                            {"type": "text", "content": fragment_text},
                        ]
        source["merged_from"] = [str(target.get("block_uid") or target.get("id") or "").strip()]
        source_by_uid[str(source.get("block_uid") or source.get("id") or "").strip()] = source
        removed_uids.add(str(target.get("block_uid") or target.get("id") or "").strip())

    if not removed_uids:
        return 0

    merged_count = len(source_by_uid)
    kept: list[dict[str, Any]] = []
    for row in rows:
        uid = str(row.get("block_uid") or row.get("id") or "").strip()
        if uid in removed_uids:
            continue
        kept.append(row)
    rows[:] = kept
    # 全局重排 block_seq，保持阅读序连续
    for index, row in enumerate(rows, start=1):
        row["block_seq"] = index
    return merged_count


@dataclass
class StructuredResult:
    """结构化结果对象。"""
    nodes: List[Dict[str, Any]] = field(default_factory=list)
    edges: List[Dict[str, Any]] = field(default_factory=list)
    index_rows: List[Dict[str, Any]] = field(default_factory=list)
    stats: Dict[str, Any] = field(default_factory=dict)


def build_structured_from_rawfiles(
    parsed_dir: Path,
    doc_id: str,
    doc_name: str = "",
    llm_client: Optional["LLMClient"] = None,
    options: Optional[Dict[str, Any]] = None
) -> StructuredResult:
    """
    从原始解析结果构建结构化对象。
    
    Args:
        parsed_dir: 解析结果目录，应包含 mineru_raw/ 子目录
        doc_id: 文档ID
        doc_name: 文档名称
        llm_client: 可选的 LLM 客户端，用于标题层级细化
        options: 可选配置项
            - use_llm: 是否使用 LLM 细化 (默认 True)
            - llm_model: 指定标题层级细化使用的模型配置名
            - derive_version: 推导版本标识
    
    Returns:
        StructuredResult: 包含 nodes, edges, index_rows, stats
    """
    opts = options or {}
    use_llm = opts.get("use_llm", True)
    llm_model = str(opts.get("llm_model") or "").strip() or None
    derive_version = opts.get("derive_version", "v1")
    
    raw_dir = parsed_dir / "mineru_raw"
    if not raw_dir.exists():
        raw_dir = parsed_dir
    
    parsed_blocks, page_size_map, parser_version, layout_payload, model_payload, middle_payload = load_raw(raw_dir)
    type_score_map = _model_type_recognition_map(model_payload)
    text_score_map = _middle_text_recognition_scores(middle_payload)
    layout_candidates = build_layout_candidates(layout_payload)
    model_media_candidates = build_model_media_candidate_map(model_payload)
    middle_region_map = _middle_media_region_map(middle_payload)
    formula_number_map = _model_formula_number_map(model_payload)
    derived_formula_number_map = _derive_formula_number_bbox_map(
        parsed_blocks,
        middle_payload,
        page_size_map,
    )
    for _page_idx, _numbers in derived_formula_number_map.items():
        if not formula_number_map.get(_page_idx):
            formula_number_map[_page_idx] = _numbers
    
    if not parsed_blocks:
        return StructuredResult(stats={"error": "no_parsed_blocks", "raw_dir": str(raw_dir)})

    # v2 的 table.content.html 可能为空，但同次解析的旧 content_list / middle /
    # 原始 content.md 仍有表体。先恢复原始表 HTML，再提取 plain_text、语义和
    # 单元格坐标；否则后续所有表格派生字段都会一起变空。
    table_primary_source = (
        SOURCE_CONTENT_LIST_V1
        if not (raw_dir / "content_list_v2.json").exists()
        and (raw_dir / "content_list.json").exists()
        else SOURCE_CONTENT_LIST_V2
    )
    table_html_info, table_html_recovery_stats = recover_table_html_assets(
        parsed_blocks,
        raw_dir,
        middle_payload,
        page_size_map=page_size_map,
        extra_markdown_paths=[raw_dir / "content.md", parsed_dir / "content.md"],
        primary_source=table_primary_source,
    )
    
    ts = now_iso()
    rows: list[dict[str, Any]] = []
    block_seq_global = 0
    
    for page_idx, page_blocks in enumerate(parsed_blocks):
        if not isinstance(page_blocks, list):
            continue
        page_width, page_height = page_size_map.get(page_idx, (0.0, 0.0))
        page_layout_candidates = layout_candidates.get(page_idx, [])
        middle_pos = 0
        eq_pos = 0
        page_aligned_media_bboxes = build_order_aligned_media_bbox_map(
            page_blocks,
            model_media_candidates.get(page_idx, [])
        )
        
        for i, block in enumerate(page_blocks, start=1):
            block_type = str(block.get("type", ""))
            table_html_meta = table_html_info.get((page_idx, i - 1)) if block_type == "table" else None
            content = block.get("content", {})
            if not isinstance(content, dict):
                content = {}
            x1, y1, x2, y2 = parse_bbox(block.get("bbox"))
            is_aux_block = block_type in ("page_header", "page_number", "page_footer")
            middle_idx = None if is_aux_block else middle_pos
            if not is_aux_block:
                middle_pos += 1
            
            list_items = content.get("list_items")
            if block_type == "list" and isinstance(list_items, list) and len(list_items) > 1:
                for li, item in enumerate(list_items, start=1):
                    item_content: dict[str, Any] = {
                        "list_type": content.get("list_type"),
                        "list_items": [item]
                    }
                    media_bbox_info = enrich_media_content_bboxes(
                        block_type,
                        item_content,
                        model_media_candidates.get(page_idx, []),
                        page_aligned_media_bboxes.get(i)
                    )
                    block_seq_global += 1
                    block_uid = f"{doc_id}:{page_idx}:{i}:li{li}"
                    plain_text = extract_plain_text("list", item_content)
                    resolved_bbox = resolve_layout_bbox(
                        page_layout_candidates,
                        plain_text,
                        ("list_item", "paragraph", "text")
                    )
                    item_x1, item_y1, item_x2, item_y2 = resolved_bbox or (x1, y1, x2, y2)
                    rows.append({
                        "id": len(rows) + 1,
                        "doc_id": doc_id,
                        "doc_name": doc_name,
                        "page_idx": page_idx,
                        "page_width": page_width,
                        "page_height": page_height,
                        "block_seq": block_seq_global,
                        "block_uid": block_uid,
                        "block_type": block_type,
                        "content_json": item_content,
                        "plain_text": plain_text,
                        "bbox_abs_x1": item_x1,
                        "bbox_abs_y1": item_y1,
                        "bbox_abs_x2": item_x2,
                        "bbox_abs_y2": item_y2,
                        "created_at": ts,
                        "updated_at": ts,
                        "caption_bboxes": media_bbox_info.get("caption_bboxes"),
                        "footnote_bboxes": media_bbox_info.get("footnote_bboxes"),
                        "table_header_bbox": None,
                        "equation_number_bbox": None,
                        "middle_idx": middle_idx,
                    })
                continue
            
            block_seq_global += 1
            block_uid = f"{doc_id}:{page_idx}:{i}"
            plain_text = extract_plain_text(block_type, content)
            aligned_media_bboxes = page_aligned_media_bboxes.get(i)
            if middle_idx is not None:
                middle_entry = middle_region_map.get(page_idx, {}).get(middle_idx)
                if middle_entry:
                    aligned_media_bboxes = dict(aligned_media_bboxes or {})
                    for _mkey in ("caption_bboxes", "footnote_bboxes"):
                        if middle_entry.get(_mkey) and not aligned_media_bboxes.get(_mkey):
                            aligned_media_bboxes[_mkey] = middle_entry[_mkey]
            media_bbox_info = enrich_media_content_bboxes(
                block_type,
                content,
                model_media_candidates.get(page_idx, []),
                aligned_media_bboxes
            )
            equation_number_bbox: list[float] | None = None
            if block_type == "equation_interline":
                _page_numbers = formula_number_map.get(page_idx) or []
                if eq_pos < len(_page_numbers):
                    equation_number_bbox = _page_numbers[eq_pos]
                eq_pos += 1
            table_header_bbox: list[float] | None = None
            if block_type == "table" and middle_idx is not None:
                _middle_entry = middle_region_map.get(page_idx, {}).get(middle_idx)
                if _middle_entry:
                    _body = _middle_entry.get("body_bbox")
                    _rc = _middle_entry.get("row_count")
                    if _body and not _rc:
                        _html = content.get("html") if isinstance(content.get("html"), str) else None
                        if _html:
                            _rc = len(re.findall(r"<tr[ >]", _html, re.IGNORECASE))
                    if _body and _rc and _rc >= 1:
                        table_header_bbox = [_body[0], _body[1], _body[2], _body[1] + (_body[3] - _body[1]) / _rc]
            preferred_layout_types: dict[str, tuple[str, ...]] = {
                "title": ("title",),
                "paragraph": ("text", "paragraph"),
                "table": ("table",),
                "image": ("image", "figure"),
                "equation_interline": ("equation", "interline_equation", "text"),
                "list": ("list",)
            }
            resolved_bbox = resolve_layout_bbox(
                page_layout_candidates,
                plain_text,
                preferred_layout_types.get(block_type, ("text", block_type))
            )
            row_x1, row_y1, row_x2, row_y2 = resolved_bbox or (x1, y1, x2, y2)
            rows.append({
                "id": len(rows) + 1,
                "doc_id": doc_id,
                "doc_name": doc_name,
                "page_idx": page_idx,
                "page_width": page_width,
                "page_height": page_height,
                "block_seq": block_seq_global,
                "block_uid": block_uid,
                "block_type": block_type,
                "content_json": content,
                "plain_text": plain_text,
                "bbox_abs_x1": row_x1,
                "bbox_abs_y1": row_y1,
                "bbox_abs_x2": row_x2,
                "bbox_abs_y2": row_y2,
                "created_at": ts,
                "updated_at": ts,
                "caption_bboxes": media_bbox_info.get("caption_bboxes"),
                "footnote_bboxes": media_bbox_info.get("footnote_bboxes"),
                "table_header_bbox": table_header_bbox,
                "equation_number_bbox": equation_number_bbox,
                "middle_idx": middle_idx,
                "table_html_source": table_html_meta.get("table_html_source") if table_html_meta else None,
                "table_html_recovered": table_html_meta.get("table_html_recovered") if table_html_meta else None,
            })
    
    continuation_merges = _merge_mineru_continuation_rows(rows, middle_payload)
    # 必须在跨页续接合并之后：合并会删行、改变相邻关系
    text_reattaches = _reattach_merged_continuation_text(rows, middle_payload)
    
    toc_row_ids = detect_toc_row_ids(rows)
    toc_pages = {int(r["page_idx"]) for r in rows if int(r["id"]) in toc_row_ids}
    
    heading_stack: dict[int, str] = {}
    number_anchor_uid: dict[str, str] = {}
    recent_struct_anchor_uid: str | None = None
    toc_root_uid: str | None = None
    toc_number_anchor_uid: dict[str, str] = {}
    derived_level_by_uid: dict[str, int] = {}
    active_equation_explain_uid: str | None = None
    active_equation_explain_page_idx: int | None = None
    node_by_uid: dict[str, dict[str, Any]] = {}
    formula_group: list[str] = []

    def attach_explanation_to_group(paragraph_uid: str) -> None:
        for group_uid in formula_group:
            group_node = node_by_uid.get(group_uid)
            if group_node is not None:
                group_node.setdefault("explanation_uids", [])
                if paragraph_uid not in group_node["explanation_uids"]:
                    group_node["explanation_uids"].append(paragraph_uid)
    
    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []
    index_rows: list[dict[str, Any]] = []
    derived_rows: list[dict[str, Any]] = []
    
    excluded_types: set[str] = set()  # 展示层全量可见；05 语义层自行收敛页眉/页脚
    page_roles = classify_page_roles(rows, toc_pages=set(toc_pages))
    body_start_page = detect_body_start_page(rows, set(toc_pages))
    active_document_part: str | None = None
    front_matter_roles = {
        PageRole.COVER, PageRole.PUBLICATION_PAGE, PageRole.NOTICE,
        PageRole.REVISION_NOTES, PageRole.TOC, PageRole.PREFACE,
    }
    
    for i, row in enumerate(rows):
        content = row["content_json"]
        raw_level = content.get("level") if isinstance(content, dict) else None
        derived_level = None
        confidence = 0.0
        derived_by = "rule"
        title_path = None
        parent_uid = None
        block_type = row["block_type"] or ""
        text = row["plain_text"] or ""
        # 短行提升：改 row 自身而不只是局部变量——本循环之后的 caption 收集等步骤还会读
        # row["block_type"]，只改局部变量会让同一行在不同步骤里类型不一致。
        promoted_short_heading = False
        if is_short_standalone_heading(block_type, text, row):
            block_type = "title"
            row["block_type"] = "title"
            promoted_short_heading = True
        is_toc_row = int(row["id"]) in toc_row_ids
        is_toc_page = int(row["page_idx"]) in toc_pages
        compact_text = re.sub(r"\s+", "", text)
        page_role = page_roles.get(int(row["page_idx"]), PageRole.UNKNOWN)
        document_part = resolve_document_part(
            int(row["page_idx"]), page_role, body_start_page
        ).value
        furniture = is_page_furniture(block_type, text)
        layout_category = "furniture" if furniture else "content"
        node_page_role = page_role_for_block(block_type, page_role, text)
        front_matter_flat = (
            document_part == "front_matter"
            and page_role != PageRole.TOC
        )

        # 部位变化时重置标题栈/锚点，保证 parent 不跨部位
        if document_part != active_document_part:
            heading_stack.clear()
            number_anchor_uid.clear()
            toc_number_anchor_uid.clear()
            recent_struct_anchor_uid = None
            active_document_part = document_part
        
        if block_type == "title":
            if front_matter_flat:
                derived_level, confidence, by = None, 0.0, "part"
            elif page_role in front_matter_roles:
                derived_level, confidence, by = 1, 0.7, "part"
            elif promoted_short_heading:
                # 短行提升的标题没有编号可推层级。必须给一个具体 level：留 None 的话
                # canonical 层会按默认 level=1 处理，把它当顶级标题、把 section_path 冲散。
                # 挂到当前最深标题之下（无标题则顶级）。
                derived_level = (max(heading_stack) + 1) if heading_stack else 1
                confidence, by = 0.55, "short_line"
            else:
                derived_level, confidence, by = infer_title_level(row["plain_text"] or "", raw_level)
            derived_by = by

            if is_toc_row:
                title_path = None
                parent_uid = None
                derived_by = "toc" if derived_by == "none" else f"toc+{derived_by}"
                if compact_text in ("目录", "目次"):
                    toc_root_uid = row["block_uid"]
                    derived_level = None
                else:
                    struct_no = extract_struct_number(text)
                    if struct_no:
                        derived_level = infer_struct_level(text)
                        parent_candidate = None
                        if "." in struct_no:
                            parts = struct_no.split(".")
                            for end in range(len(parts) - 1, 0, -1):
                                cand = ".".join(parts[:end])
                                if cand in toc_number_anchor_uid:
                                    parent_candidate = toc_number_anchor_uid[cand]
                                    break
                        parent_uid = parent_candidate or toc_root_uid
                        toc_number_anchor_uid[struct_no] = row["block_uid"]
                    elif toc_root_uid:
                        parent_uid = toc_root_uid
                        derived_level = None
            elif derived_level is not None:
                for lv in list(heading_stack.keys()):
                    if lv >= derived_level:
                        del heading_stack[lv]
                parent_uid = heading_stack.get(derived_level - 1)
                heading_stack[derived_level] = row["block_uid"]
                title_path = ">".join(heading_stack[k] for k in sorted(heading_stack.keys()))
                struct_no = extract_struct_number(text)
                if struct_no:
                    number_anchor_uid[struct_no] = row["block_uid"]
                recent_struct_anchor_uid = row["block_uid"]
        else:
            if block_type not in excluded_types and not furniture:
                if front_matter_flat:
                    derived_level = None
                    parent_uid = None
                    title_path = None
                elif is_toc_row or is_toc_page:
                    struct_no = extract_struct_number(text)
                    if struct_no:
                        derived_level = infer_struct_level(text)
                        parent_candidate = None
                        if "." in struct_no:
                            parts = struct_no.split(".")
                            for end in range(len(parts) - 1, 0, -1):
                                cand = ".".join(parts[:end])
                                if cand in toc_number_anchor_uid:
                                    parent_candidate = toc_number_anchor_uid[cand]
                                    break
                        parent_uid = parent_candidate or toc_root_uid
                        toc_number_anchor_uid[struct_no] = row["block_uid"]
                    elif toc_root_uid:
                        parent_uid = toc_root_uid
                    derived_by = "toc" if derived_by == "none" else f"toc+{derived_by}"
                    title_path = None
                else:
                    treat_as_heading = should_treat_as_struct_heading(block_type, text, is_toc_row, is_toc_page)
                    if treat_as_heading:
                        derived_level = infer_struct_level(text)
                        if derived_level is not None:
                            confidence = max(confidence, 0.93)
                            derived_by = "rule"
                            for lv in list(heading_stack.keys()):
                                if lv >= derived_level:
                                    del heading_stack[lv]
                            parent_uid = heading_stack.get(derived_level - 1)
                            heading_stack[derived_level] = row["block_uid"]
                            title_path = ">".join(heading_stack[k] for k in sorted(heading_stack.keys()))
                            struct_no = extract_struct_number(text)
                            if struct_no:
                                number_anchor_uid[struct_no] = row["block_uid"]
                            recent_struct_anchor_uid = row["block_uid"]
                    else:
                        if heading_stack:
                            title_path = ">".join(heading_stack[k] for k in sorted(heading_stack.keys()))
                            parent_uid = heading_stack[max(heading_stack.keys())]
                        struct_no = extract_struct_number(text)
                        if struct_no:
                            parts = struct_no.split(".")
                            for end in range(len(parts) - 1, 0, -1):
                                candidate = ".".join(parts[:end])
                                cand_uid = number_anchor_uid.get(candidate)
                                if cand_uid:
                                    parent_uid = cand_uid
                                    break
                            if struct_no not in number_anchor_uid:
                                number_anchor_uid[struct_no] = row["block_uid"]
                            recent_struct_anchor_uid = row["block_uid"]
                        elif not (is_toc_row or is_toc_page) and recent_struct_anchor_uid:
                            parent_uid = recent_struct_anchor_uid
            else:
                derived_by = "meta"
        
        prev_uid = rows[i - 1]["block_uid"] if i > 0 else None
        next_uid = rows[i + 1]["block_uid"] if i + 1 < len(rows) else None
        explain_uid, explain_type, exp_conf, exp_by = derive_explain_target(rows, i)
        
        row_page_idx = int(row["page_idx"])
        if block_type in ("paragraph", "list"):
            if explain_uid and explain_type == "equation":
                active_equation_explain_uid = explain_uid
                active_equation_explain_page_idx = row_page_idx
                parent_uid = explain_uid
                attach_explanation_to_group(row["block_uid"])
            elif (
                active_equation_explain_uid
                and active_equation_explain_page_idx == row_page_idx
                and is_equation_explain_continuation(text)
            ):
                explain_uid = active_equation_explain_uid
                explain_type = "equation"
                exp_conf = max(exp_conf, 0.72)
                exp_by = "rule"
                parent_uid = active_equation_explain_uid
                attach_explanation_to_group(row["block_uid"])
            elif is_equation_explain_continuation(text):
                recent_equation_uid = find_recent_equation_uid(rows, i)
                if recent_equation_uid:
                    active_equation_explain_uid = recent_equation_uid
                    active_equation_explain_page_idx = row_page_idx
                    explain_uid = recent_equation_uid
                    explain_type = "equation"
                    exp_conf = max(exp_conf, 0.76)
                    exp_by = "rule"
                    parent_uid = recent_equation_uid
                    attach_explanation_to_group(row["block_uid"])
                else:
                    active_equation_explain_uid = None
                    active_equation_explain_page_idx = None
            else:
                active_equation_explain_uid = None
                active_equation_explain_page_idx = None
        elif block_type in ("equation_interline", "title", "table", "image", "page_header", "page_number"):
            active_equation_explain_uid = None
            active_equation_explain_page_idx = None
            if block_type == "equation_interline":
                formula_group.append(row["block_uid"])
            else:
                formula_group = []

        if front_matter_flat:
            derived_level = None
            parent_uid = None
            title_path = None
        
        if exp_conf > confidence:
            confidence = exp_conf
        if exp_by != "none":
            derived_by = "rule"
        
        if (
            derived_level is None and parent_uid
            and not front_matter_flat
            and not (is_toc_row or is_toc_page)
        ):
            parent_level = derived_level_by_uid.get(parent_uid)
            if parent_level is not None:
                derived_level = parent_level + 1
        
        page_width = float(row["page_width"] or 0.0)
        page_height = float(row["page_height"] or 0.0)
        ax1 = float(row["bbox_abs_x1"])
        ay1 = float(row["bbox_abs_y1"])
        ax2 = float(row["bbox_abs_x2"])
        ay2 = float(row["bbox_abs_y2"])
        
        use_1000_scale = page_width > 0 and page_height > 0 and (ax2 > page_width * 1.2 or ay2 > page_height * 1.2)
        if use_1000_scale:
            nx1 = ax1 / 1000.0
            ny1 = ay1 / 1000.0
            nx2 = ax2 / 1000.0
            ny2 = ay2 / 1000.0
            bbox_source = "mixed_1000"
        else:
            nx1 = (ax1 / page_width) if page_width else None
            ny1 = (ay1 / page_height) if page_height else None
            nx2 = (ax2 / page_width) if page_width else None
            ny2 = (ay2 / page_height) if page_height else None
            bbox_source = "mixed_page"

        row_page_idx = int(row["page_idx"])
        type_recognition_score = _nearest_type_score(
            type_score_map.get(row_page_idx, []), nx1, ny1, nx2, ny2
        )
        text_recognition_score = None
        _row_middle_idx = row.get("middle_idx")
        if _row_middle_idx is not None:
            page_text_scores = text_score_map.get(row_page_idx, [])
            if _row_middle_idx < len(page_text_scores):
                text_recognition_score = page_text_scores[_row_middle_idx]
        nearest_det = _nearest_type_det(
            type_score_map.get(row_page_idx, []), nx1, ny1, nx2, ny2
        )
        node_source, node_confidence = resolve_node_source_confidence(
            block_type,
            nearest_det[0] if nearest_det else None,
            nearest_det[1] if nearest_det else None,
        )
        
        if derived_level is not None:
            derived_level_by_uid[row["block_uid"]] = int(derived_level)
        
        prev_uid = rows[i - 1]["block_uid"] if i > 0 else None
        next_uid = rows[i + 1]["block_uid"] if i + 1 < len(rows) else None
        
        image_path = None
        table_html = None
        math_content = None
        table_type = None
        math_type = None
        if isinstance(content, dict):
            image_source = content.get("image_source")
            if isinstance(image_source, dict):
                p = image_source.get("path")
                if isinstance(p, str):
                    image_path = p
            table_html = content.get("html") if isinstance(content.get("html"), str) else None
            table_type = content.get("table_type") if isinstance(content.get("table_type"), str) else None
            math_content = content.get("math_content") if isinstance(content.get("math_content"), str) else None
            math_type = content.get("math_type") if isinstance(content.get("math_type"), str) else None
        formula_number = None
        formula_body = None
        if block_type == "equation_interline":
            formula_number = _extract_formula_tag(math_content)
            formula_body = _strip_formula_tag(math_content)

        caption_text = None
        footnote_text = None
        if block_type in ("table", "image") and isinstance(content, dict):
            caption_key = "table_caption" if block_type == "table" else "image_caption"
            footnote_key = "table_footnote" if block_type == "table" else "image_footnote"
            caption_text = extract_media_fragment_text(content.get(caption_key)) or None
            footnote_text = extract_media_fragment_text(content.get(footnote_key)) or None

        related_refs = collect_media_related_block_refs(row, rows)
        caption_block_uids = related_refs.get("caption_block_uids", [])
        footnote_block_uids = related_refs.get("footnote_block_uids", [])
        caption_bboxes = extract_media_bbox_list(row.get("caption_bboxes"))
        footnote_bboxes = extract_media_bbox_list(row.get("footnote_bboxes"))
        
        derived_row = {
            "block_uid": row["block_uid"],
            "page_seq": int(row["page_idx"]) + 1,
            "sub_type": content.get("list_type") if isinstance(content, dict) else None,
            "bbox_norm_x1": nx1,
            "bbox_norm_y1": ny1,
            "bbox_norm_x2": nx2,
            "bbox_norm_y2": ny2,
            "bbox_source": bbox_source,
            "raw_title_level": raw_level if isinstance(raw_level, int) else None,
            "derived_title_level": derived_level,
            "title_path": title_path,
            "parent_block_uid": parent_uid,
            "prev_block_uid": prev_uid,
            "next_block_uid": next_uid,
            "explain_for_block_uid": explain_uid,
            "explain_type": explain_type,
            "table_type": table_type,
            "table_nest_level": content.get("table_nest_level") if isinstance(content, dict) else None,
            "table_html": table_html,
            "table_html_source": row.get("table_html_source"),
            "table_html_recovered": row.get("table_html_recovered"),
            "math_type": math_type,
            "math_content": math_content,
            "formula_number": formula_number,
            "formula_body": formula_body,
            "image_path": image_path,
            "caption_block_uid": caption_block_uids[0] if len(caption_block_uids) == 1 else None,
            "caption_block_uids": caption_block_uids or None,
            "caption_bboxes": caption_bboxes or None,
            "footnote_block_uid": footnote_block_uids[0] if len(footnote_block_uids) == 1 else None,
            "footnote_block_uids": footnote_block_uids or None,
            "footnote_bboxes": footnote_bboxes or None,
            "quality_score": None,
            "derived_confidence": confidence,
            "derived_by": derived_by,
            "derive_version": derive_version,
            "parser_version": parser_version,
            "updated_at": ts,
        }
        derived_rows.append(derived_row)
        
        if block_type not in excluded_types:
            if block_type == "list" and not text.strip():
                pass
            else:
                node = {
                    "id": row["block_uid"],
                    "block_uid": row["block_uid"],
                    "block_type": block_type,
                    "page_idx": row["page_idx"],
                    "block_seq": row["block_seq"],
                    "plain_text": text,
                    "bbox": [nx1, ny1, nx2, ny2] if all(v is not None for v in [nx1, ny1, nx2, ny2]) else None,
                    "bbox_source": bbox_source,
                    "derived_level": derived_level,
                    "title_path": title_path,
                    "parent_uid": parent_uid,
                    "derived_by": derived_by,
                    "derived_confidence": confidence,
                    "source": node_source,
                    "confidence": node_confidence,
                    "layout_category": layout_category,
                    "document_part": document_part,
                    "page_role": node_page_role.value if isinstance(node_page_role, PageRole) else str(node_page_role),
                    "type_recognition_score": type_recognition_score,
                    "text_recognition_score": text_recognition_score,
                    "image_path": image_path,
                    "table_html": table_html,
                    "table_html_source": row.get("table_html_source"),
                    "table_html_recovered": row.get("table_html_recovered"),
                    "math_content": math_content,
                    "formula_number": formula_number,
                    "formula_body": formula_body,
                    "caption_block_uid": caption_block_uids[0] if len(caption_block_uids) == 1 else None,
                    "caption_block_uids": caption_block_uids or None,
                    "caption_bboxes": caption_bboxes or None,
                    "caption": caption_text,
                    "footnote_block_uid": footnote_block_uids[0] if len(footnote_block_uids) == 1 else None,
                    "footnote_block_uids": footnote_block_uids or None,
                    "footnote_bboxes": footnote_bboxes or None,
                    "footnote": footnote_text,
                    "table_header_bbox": row.get("table_header_bbox"),
                    "equation_number_bbox": row.get("equation_number_bbox"),
                    "content_json": row.get("content_json"),
                    "page_width": row.get("page_width"),
                    "page_height": row.get("page_height"),
                    "page_bboxes": row.get("page_bboxes"),
                    "merged_from": row.get("merged_from"),
                }
                nodes.append(node)
                node_by_uid[row["block_uid"]] = node
                
                index_row = {
                    "block_uid": row["block_uid"],
                    "block_type": block_type,
                    "page_idx": row["page_idx"],
                    "block_seq": row["block_seq"],
                    "plain_text": text[:500] if text else "",
                    "derived_level": derived_level,
                    "title_path": title_path,
                    "parent_uid": parent_uid,
                    "caption_block_uid": caption_block_uids[0] if len(caption_block_uids) == 1 else None,
                    "caption_block_uids": caption_block_uids or None,
                    "caption_bboxes": caption_bboxes or None,
                    "footnote_block_uid": footnote_block_uids[0] if len(footnote_block_uids) == 1 else None,
                    "footnote_block_uids": footnote_block_uids or None,
                    "footnote_bboxes": footnote_bboxes or None,
                }
                index_rows.append(index_row)
    
    included_uids: set[str] = {n["block_uid"] for n in nodes}
    
    for node in nodes:
        uid = node["block_uid"]
        parent_uid = node.get("parent_uid")
        if parent_uid and parent_uid in included_uids:
            edges.append({
                "id": f"s-parent-{uid}",
                "from": parent_uid,
                "to": uid,
                "kind": "strong",
                "label": "parent",
                "color": "#1d4ed8"
            })
        
        prev_uid = None
        next_uid = None
        for j, r in enumerate(rows):
            if r["block_uid"] == uid:
                if j > 0:
                    prev_uid = rows[j - 1]["block_uid"]
                if j + 1 < len(rows):
                    next_uid = rows[j + 1]["block_uid"]
                break
        
        if prev_uid and prev_uid in included_uids:
            edges.append({
                "id": f"w-prev-{uid}",
                "from": prev_uid,
                "to": uid,
                "kind": "weak",
                "label": "prev_next",
                "color": "#6b7280"
            })
        
        explain_uid = node.get("explain_for_uid")
        if explain_uid and explain_uid in included_uids:
            edges.append({
                "id": f"w-exp-{uid}",
                "from": uid,
                "to": explain_uid,
                "kind": "weak",
                "label": node.get("explain_type") or "explain",
                "color": "#b45309"
            })
    
    stats = {
        "total_blocks": len(rows),
        "nodes_count": len(nodes),
        "edges_count": len(edges),
        "index_rows_count": len(index_rows),
        # 标题 LLM 复核由 solo2json 在建块后、落 jsonl 前调用 title_level_refiner 承担
        # （见 solo2json._resolve_title_levels）；本引擎只产规则层级。
        "llm_status": "disabled",
        "derive_version": derive_version,
        "parser_version": parser_version,
        "toc_pages": list(toc_pages),
        "title_candidates": len([row for row in rows if row.get("block_type") == "title"]),
        "continuation_merges": continuation_merges,
        "continuation_text_reattaches": text_reattaches,
        "table_html_recovery": table_html_recovery_stats,
    }
    
    return StructuredResult(
        nodes=nodes,
        edges=edges,
        index_rows=index_rows,
        stats=stats
    )

__all__ = [
    "StructuredResult",
    "build_structured_from_rawfiles",
    "collect_media_related_block_refs",
    "geometric_caption_uid",
    "is_short_standalone_heading",
    "media_row_bbox_norm",
]
