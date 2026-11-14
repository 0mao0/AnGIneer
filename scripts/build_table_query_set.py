# -*- coding: utf-8 -*-
"""规范库参数表 → 问表题集 table-query-standards-v1（eval.bundle.v2，只产文件不注册）。

背景（2026-11-14 问表施工，方案 T5）：table_sql 工具的双闸之「上线闸」——
numeric 金标零判官（numeric_eval 复用官方 officeqa_reward 确定性判分），
分数达标才开 ANGINEER_TABLE_SQL 默认闸。

出题面（确定性选取，跑两次产物逐字节一致）：
  standards 组库文件内 std-water 库的 canonical_tables，
  numeric_dense/mapping_enum 型、3≤row_count≤60、col_count≥2，按 table_id 排序取前 N 张。

题型（金标从单元格原文机械导出，入库前人工抽查 review 文件）：
  - 单点查值：首列键值唯一时，「…{首列}为{键值}时{目标数值列}是多少？」gold=该格原文；
  - 聚合最值：「…{目标数值列}最大是多少？」gold=该行原文数值格。

注册是独立动作（officeqa 同款纪律；import_bundle 收 dict 载荷非路径——officeqa 头注那行是旧签）：
  import json
  from evals_core.dataset import manager
  manager.import_bundle(json.load(open(r"data/evals/datasets/table-query-standards-v1.json", encoding="utf-8")))
  然后手验 eval_question 行数 == 输出条数。

跑基线（开/关配对）：
  开：ANGINEER_TABLE_SQL=1 起本地 aichat-api → run-now 该集
  关：不设该环境变量重跑——差值即问表净贡献。
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "docs-core" / "src"))
sys.path.insert(0, str(ROOT / "services" / "evals-core" / "src"))

from docs_core.step09_query.table_sql.service import (  # noqa: E402  与运行时同源的列算法
    _build_columns,
    _load_json_rows,
)

GROUP_DB = ROOT / "data" / "knowledge" / "groups" / "standards.sqlite"
META_DB = ROOT / "data" / "knowledge" / "knowledge_meta.sqlite"
OUT_BUNDLE = ROOT / "data" / "evals" / "datasets" / "table-query-standards-v1.json"
OUT_REVIEW = ROOT / "data" / "evals" / "datasets" / "table-query-standards-v1.review.json"

DATASET_ID = "table-query-standards-v1"
LIBRARY_ID = "std-water"
MAX_TABLES = 12
SINGLE_POINTS_PER_TABLE = 4

ANSWER_FORMAT = "数值结论放在最后一行，格式：FINAL: <数值（含必要单位）>"


def _usability(table):
    """可出题判据：≥3 数据行、有键列外的 REAL 列（列算法与运行时同源）。"""
    header_rows = _load_json_rows(table["header_rows_json"])
    body_rows = _load_json_rows(table["body_rows_json"])
    if not header_rows and body_rows:
        header_rows, body_rows = body_rows[:1], body_rows[1:]
    if len(body_rows) < 3:
        return None
    names, types, ncols = _build_columns(header_rows, body_rows)
    numeric_cols = [i for i, t in enumerate(types) if t == "REAL" and i != 0]
    if ncols < 2 or not numeric_cols:
        return None
    return header_rows, body_rows, names, types, numeric_cols


def _pick_tables():
    import sqlite3

    meta = sqlite3.connect(f"file:{META_DB}?mode=ro", uri=True)
    meta.row_factory = sqlite3.Row
    doc_lib = {r["id"]: r["library_id"] for r in meta.execute(
        "SELECT id, library_id FROM nodes WHERE type='document'"
    )}
    doc_title = {r["id"]: r["title"] for r in meta.execute(
        "SELECT id, title FROM nodes WHERE type='document'"
    )}

    conn = sqlite3.connect(f"file:{GROUP_DB}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT table_id, doc_id, title, header_rows_json, body_rows_json"
        " FROM canonical_tables"
        " WHERE table_type IN ('numeric_dense','mapping_enum')"
        "   AND row_count >= 3 AND row_count <= 60 AND col_count >= 2"
        " ORDER BY table_id"
    ).fetchall()
    # 按 id 序扫（确定性），跳过不可出题的表（如疏浚定额编号表：无 REAL 列）直到凑满
    picked = []
    for row in rows:
        if doc_lib.get(row["doc_id"]) != LIBRARY_ID:
            continue
        if _usability(row) is None:
            continue
        picked.append(row)
        if len(picked) >= MAX_TABLES:
            break
    conn.close()
    meta.close()
    return picked, doc_title


def _build_items():
    picked, doc_title = _pick_tables()
    items = []
    review_rows = []
    for table in picked:
        header_rows = _load_json_rows(table["header_rows_json"])
        body_rows = _load_json_rows(table["body_rows_json"])
        if not header_rows and body_rows:
            header_rows, body_rows = body_rows[:1], body_rows[1:]
        if len(body_rows) < 3:
            continue
        names, types, ncols = _build_columns(header_rows, body_rows)
        if ncols < 2:
            continue
        table_title = (table["title"] or "").strip() or "（无表名）"
        source_hint = f"《{doc_title.get(table['doc_id'], '')}》{table_title}"
        key_col = 0  # 首列当键列（与 row_keys 口径一致）
        numeric_cols = [i for i, t in enumerate(types) if t == "REAL" and i != key_col]
        if not numeric_cols:
            continue

        base_seq = 0
        # 单点查值：键值唯一的前几行 × 首个数值列
        key_values = [row[0] if row else "" for row in body_rows]
        for row_idx, row in enumerate(body_rows):
            if base_seq >= SINGLE_POINTS_PER_TABLE:
                break
            key = row[key_col] if len(row) > key_col else ""
            if not key or key_values.count(key) != 1:
                continue
            col_idx = numeric_cols[0]
            cell = row[col_idx] if len(row) > col_idx else ""
            if not cell:
                continue
            base_seq += 1
            qid = f"tq-{table['table_id']}-p{base_seq}".replace(":", "-")
            items.append({
                "question_id": qid,
                "question": f"根据{source_hint}：当「{names[key_col]}」为「{key}」时，「{names[col_idx]}」是多少？",
                "task_type": "table_qa",
                "intent_level": "L2",
                "library_id": LIBRARY_ID,
                "doc_ids": [table["doc_id"]],
                "difficulty": "medium",
                "tags": ["table_query", "standards", "point_lookup"],
                "question_family": "table_query_standards",
                "retrieval": {"gold_doc_ids": [table["doc_id"]], "notes": "问表题集：表级定位由 table_search 承担"},
                "numeric": {"answer": cell, "tolerance": 0.0, "gold_table_id": table["table_id"]},
            })
            review_rows.append({"question_id": qid, "table_id": table["table_id"], "kind": "point", "gold": cell})

        # 聚合最值：最后一个数值列的 MAX（取该行原文格）
        col_idx = numeric_cols[-1]
        best_row, best_val = None, None
        for row in body_rows:
            cell = row[col_idx] if len(row) > col_idx else ""
            try:
                val = float(cell.replace(",", "").replace("，", "").rstrip("%"))
            except ValueError:
                continue
            if best_val is None or val > best_val:
                best_row, best_val = row, val
        if best_row is not None:
            qid = f"tq-{table['table_id']}-max".replace(":", "-")
            items.append({
                "question_id": qid,
                "question": f"根据{source_hint}：「{names[col_idx]}」最大是多少？",
                "task_type": "table_qa",
                "intent_level": "L2",
                "library_id": LIBRARY_ID,
                "doc_ids": [table["doc_id"]],
                "difficulty": "medium",
                "tags": ["table_query", "standards", "aggregate"],
                "question_family": "table_query_standards",
                "retrieval": {"gold_doc_ids": [table["doc_id"]], "notes": "问表题集：聚合可由 table_sql 完成"},
                "numeric": {"answer": best_row[col_idx], "tolerance": 0.0, "gold_table_id": table["table_id"]},
            })
            review_rows.append({"question_id": qid, "table_id": table["table_id"], "kind": "max", "gold": best_row[col_idx]})
    return items, review_rows


def main() -> int:
    if not GROUP_DB.exists() or not META_DB.exists():
        print(f"[缺输入] 需要 {GROUP_DB} 与 {META_DB}（本地规范库）")
        return 1
    items, review_rows = _build_items()
    if not items:
        print("[出题失败] 未选到合规表——检查 standards 组库与 std-water 文档")
        return 1

    bundle = {
        "dataset": {
            "dataset_id": DATASET_ID,
            "title": "【问表】规范参数表查询（numeric 零判官）",
            "category": "knowledge",
            "description": "水运规范参数表单点查值与最值聚合；table_sql 上线闸题集（2026-11-14），"
                           "金标由单元格原文机械导出，配对基线＝ANGINEER_TABLE_SQL 开/关。",
            "schema_version": "eval.bundle.v2",
            "version": "1.0",
            "library_id": LIBRARY_ID,
            "meta": {
                "publisher": "AnGIneer（题源=本地规范库官方 PDF 解析表）",
                "mode": "问表（table_search 定位 + table_sql 查询）",
                "domain": "水运工程规范参数表",
                "purpose": "问表工具（text2sql 单表虚拟视图）判分上线闸",
                "source_url": "docs/plan-ls-routing.md 之外另立（问表施工 2026-11-14）",
                "source_note": "金标自动导出自 canonical_tables 单元格原文，入库前按 review 文件抽查 10 题",
                "answer_format": ANSWER_FORMAT,
            },
        },
        "items": items,
    }
    OUT_BUNDLE.parent.mkdir(parents=True, exist_ok=True)
    OUT_BUNDLE.write_text(json.dumps(bundle, ensure_ascii=False, indent=2), encoding="utf-8")
    OUT_REVIEW.write_text(
        json.dumps({"n": len(review_rows), "rows": review_rows}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"[产出] {OUT_BUNDLE}（{len(items)} 题）")
    print(f"[抽查] {OUT_REVIEW}")
    print("注册（独立动作，import_bundle 收 dict）：import json; from evals_core.dataset import manager; "
          f"manager.import_bundle(json.load(open(r'{OUT_BUNDLE}', encoding='utf-8')))  # 手验行数 == {len(items)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
