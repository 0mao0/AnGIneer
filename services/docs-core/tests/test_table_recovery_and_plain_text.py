"""Table HTML/plain-text/cells must survive the same structured parse artifacts."""

import json
from pathlib import Path

from docs_core.step04_structure.shared.table_cells import (
    TABLE_CELLS_CONFIDENCE_LOW,
    TABLE_CELLS_LAYOUT_UNUSABLE,
    TABLE_CELLS_SOURCE_UNPOSITIONED,
    enrich_graph_nodes_table_cells,
    table_html_to_plain_text,
)
from docs_core.step04_structure.shared.table_recovery import (
    SOURCE_CONTENT_LIST_V1,
    SOURCE_CONTENT_LIST_V2,
    SOURCE_MIDDLE_PREPROC,
    SOURCE_RAW_MARKDOWN,
    recover_table_html_assets,
)
from docs_core.step04_structure.shared.table_semantics import (
    enrich_graph_nodes_table_semantics,
)
from docs_core.step04_structure.solo_engine import (
    build_structured_from_rawfiles,
    extract_plain_text,
)


TABLE_A = (
    "<table><tr><td>Metric</td><td>Value</td></tr>"
    "<tr><td>Dredging</td><td>120</td></tr></table>"
)
TABLE_B = (
    "<table><tr><td>Area</td><td>Status</td></tr>"
    "<tr><td>Channel</td><td>Approved</td></tr></table>"
)
TABLE_C = (
    "<table><tr><td>Item</td><td>Note</td></tr>"
    "<tr><td>Marker</td><td>Recovered</td></tr></table>"
)


def _write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def _caption(text: str):
    return [{"type": "text", "content": text}]


def _v2_table(html: str = "", caption: str = "", bbox=None):
    return {
        "type": "table",
        "content": {
            "html": html,
            "table_caption": _caption(caption) if caption else [],
            "table_footnote": [],
        },
        "bbox": bbox or [100, 200, 800, 700],
    }


def _middle_table(html: str, *, caption: str = "", bbox=None, with_html: bool = True):
    body = {"type": "table_body", "bbox": bbox or [100, 200, 800, 700]}
    if with_html:
        body["blocks"] = [
            {"type": "table_body", "lines": [{"spans": [{"html": html}]}]}
        ]
    return {
        "type": "table",
        "bbox": bbox or [100, 200, 800, 700],
        "blocks": [
            *(
                [{"type": "table_caption", "lines": [{"spans": [{"content": caption}]}]}]
                if caption
                else []
            ),
            body,
        ],
    }


def _middle_page(*blocks, page_idx: int = 0, preproc_only: bool = False):
    return {
        "page_idx": page_idx,
        "page_size": [1000, 1000],
        "para_blocks": [] if preproc_only else list(blocks),
        "preproc_blocks": list(blocks),
    }


def test_plain_text_contains_table_body_without_repeating_caption_or_spans() -> None:
    html = (
        '<table><tr><td rowspan="2">Metric</td><td colspan="2">Values</td></tr>'
        "<tr><td>Dredging</td><td>120</td></tr></table>"
    )
    content = {
        "html": html,
        "table_caption": _caption("Table 1"),
        "table_footnote": [{"type": "text", "content": "Source: survey"}],
    }
    assert table_html_to_plain_text(html) == "Metric | Values\nDredging | 120"
    assert extract_plain_text("table", content) == (
        "Table 1 Metric | Values\nDredging | 120 Source: survey"
    )
    # Legacy callers that only put text in caption/footnote must keep working.
    assert extract_plain_text(
        "table",
        {"table_caption": _caption("Only caption"), "table_footnote": []},
    ) == "Only caption"


def test_recovery_keeps_usable_v2_and_falls_back_to_v1_table_body(tmp_path) -> None:
    blocks = [[_v2_table(TABLE_A), _v2_table("")]]
    _write_json(
        tmp_path / "content_list.json",
        [
            {"type": "table", "page_idx": 0, "table_body": TABLE_C, "bbox": [100, 200, 800, 700]},
            {"type": "table", "page_idx": 0, "table_body": TABLE_B, "bbox": [100, 200, 800, 700]},
        ],
    )
    info, stats = recover_table_html_assets(blocks, tmp_path, None, page_size_map={0: (1000, 1000)})
    assert blocks[0][0]["content"]["html"] == TABLE_A
    assert blocks[0][1]["content"]["html"] == TABLE_B
    assert info[(0, 0)]["table_html_source"] == SOURCE_CONTENT_LIST_V2
    assert info[(0, 0)]["table_html_recovered"] is False
    assert info[(0, 1)]["table_html_source"] == SOURCE_CONTENT_LIST_V1
    assert info[(0, 1)]["table_html_recovered"] is True
    assert stats == {
        "total_tables": 2,
        "recovered": 1,
        "unrecovered": 0,
        "by_source": {SOURCE_CONTENT_LIST_V2: 1, SOURCE_CONTENT_LIST_V1: 1},
    }


def test_recovery_labels_native_legacy_html_as_primary_not_recovered(tmp_path) -> None:
    blocks = [[_v2_table(TABLE_A)]]

    info, stats = recover_table_html_assets(
        blocks,
        tmp_path,
        None,
        primary_source=SOURCE_CONTENT_LIST_V1,
    )

    assert info[(0, 0)] == {
        "table_html_source": SOURCE_CONTENT_LIST_V1,
        "table_html_recovered": False,
    }
    assert stats == {
        "total_tables": 1,
        "recovered": 0,
        "unrecovered": 0,
        "by_source": {SOURCE_CONTENT_LIST_V1: 1},
    }


def test_recovery_prefers_full_preproc_html_over_short_variant(tmp_path) -> None:
    short = "<table><tr><td>Metric</td><td>Value</td></tr></table>"
    page = _middle_page(_middle_table(short), page_idx=0, preproc_only=True)
    # The same preproc block also contains a fuller table_body fragment.
    page["preproc_blocks"][0]["blocks"].append(
        {"type": "table_body", "lines": [{"spans": [{"html": TABLE_A}]}]}
    )
    blocks = [[_v2_table("")]]
    info, stats = recover_table_html_assets(
        blocks, tmp_path, {"pdf_info": [page]}, page_size_map={0: (1000, 1000)}
    )
    assert blocks[0][0]["content"]["html"] == TABLE_A
    assert info[(0, 0)]["table_html_source"] == SOURCE_MIDDLE_PREPROC
    assert stats["by_source"] == {SOURCE_MIDDLE_PREPROC: 1}


def test_recovery_uses_raw_markdown_in_document_order(tmp_path) -> None:
    blocks = [[_v2_table(""), _v2_table("")]]
    markdown = f"intro\n{TABLE_C}\nbetween\n{TABLE_A}\n"
    (tmp_path / "content.md").write_text(markdown, encoding="utf-8")
    info, stats = recover_table_html_assets(blocks, tmp_path, None)
    assert blocks[0][0]["content"]["html"] == TABLE_C
    assert blocks[0][1]["content"]["html"] == TABLE_A
    assert info[(0, 0)]["table_html_source"] == SOURCE_RAW_MARKDOWN
    assert stats["unrecovered"] == 0


def test_recovery_reads_complete_markdown_when_raw_markdown_is_a_subset(tmp_path) -> None:
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    (raw_dir / "content.md").write_text(f"{TABLE_A}\n", encoding="utf-8")
    structured_markdown = tmp_path / "structured.md"
    structured_markdown.write_text(f"{TABLE_A}\n{TABLE_C}\n", encoding="utf-8")
    blocks = [[_v2_table(TABLE_A), _v2_table("")]]

    info, stats = recover_table_html_assets(
        blocks,
        raw_dir,
        None,
        extra_markdown_paths=[structured_markdown],
    )

    assert blocks[0][1]["content"]["html"] == TABLE_C
    assert info[(0, 1)]["table_html_source"] == SOURCE_RAW_MARKDOWN
    assert stats["by_source"] == {SOURCE_CONTENT_LIST_V2: 1, SOURCE_RAW_MARKDOWN: 1}


def test_recovery_skips_ambiguous_raw_markdown_but_not_page_aware_preproc(tmp_path) -> None:
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    (raw_dir / "content.md").write_text(f"{TABLE_A}\n{TABLE_C}\n", encoding="utf-8")
    blocks = [[_v2_table("")]]
    info, stats = recover_table_html_assets(blocks, raw_dir, None)
    assert blocks[0][0]["content"]["html"] == ""
    assert info[(0, 0)]["table_html_source"] is None
    assert stats["unrecovered"] == 1


def test_recovery_retries_raw_markdown_after_preproc_narrows_missing_targets(tmp_path) -> None:
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    # Raw Markdown preserved only the two tables that were not shortened in
    # preproc; the middle page can page-locally recover the third target.
    (raw_dir / "content.md").write_text(f"{TABLE_A}\n{TABLE_C}\n", encoding="utf-8")
    blocks = [[_v2_table("")], [_v2_table("")], [_v2_table("")]]
    middle = {"pdf_info": [_middle_page(_middle_table(TABLE_B), page_idx=1, preproc_only=True)]}

    info, stats = recover_table_html_assets(
        blocks, raw_dir, middle, page_size_map={0: (1000, 1000), 1: (1000, 1000), 2: (1000, 1000)}
    )

    assert [page[0]["content"]["html"] for page in blocks] == [TABLE_A, TABLE_B, TABLE_C]
    assert info[(0, 0)]["table_html_source"] == SOURCE_RAW_MARKDOWN
    assert info[(1, 0)]["table_html_source"] == SOURCE_MIDDLE_PREPROC
    assert info[(2, 0)]["table_html_source"] == SOURCE_RAW_MARKDOWN
    assert stats["by_source"] == {SOURCE_RAW_MARKDOWN: 2, SOURCE_MIDDLE_PREPROC: 1}


def test_recovery_rejects_caption_only_or_textless_html(tmp_path) -> None:
    blocks = [[_v2_table(""), _v2_table("")]]
    _write_json(
        tmp_path / "content_list.json",
        [
            {"type": "table", "page_idx": 0, "table_body": "<table><tr><td> </td></tr></table>"},
            {"type": "table", "page_idx": 0, "table_body": "<table><tr><td></td></tr></table>"},
        ],
    )
    info, stats = recover_table_html_assets(blocks, tmp_path, None)
    assert [block["content"].get("html", "") for block in blocks[0]] == ["", ""]
    assert stats["unrecovered"] == 2
    assert all(item["table_html_source"] is None for item in info.values())


def test_unpositioned_cells_keep_content_and_declare_low_confidence() -> None:
    nodes = [{
        "block_type": "table",
        "block_uid": "d:0:1",
        "page_idx": 0,
        "bbox": [0.9, 0.5, 0.1, 0.2],  # inverted: unusable for layout
        "table_html": TABLE_A,
    }]
    enriched, stats = enrich_graph_nodes_table_cells(nodes)
    table = enriched[0]
    assert stats["enriched"] == 1
    assert table["table_cells_source"] == TABLE_CELLS_SOURCE_UNPOSITIONED
    assert table["table_cells_confidence"] == TABLE_CELLS_CONFIDENCE_LOW
    assert table["table_cells_layout_status"] == TABLE_CELLS_LAYOUT_UNUSABLE
    assert [cell["text"] for cell in table["table_cells"]] == [
        "Metric", "Value", "Dredging", "120",
    ]
    assert all(cell["bbox"] is None for cell in table["table_cells"])


def test_reenrichment_clears_stale_unpositioned_flags_when_bbox_is_usable() -> None:
    nodes = [{
        "block_type": "table",
        "block_uid": "d:0:1",
        "page_idx": 0,
        "bbox": [0.1, 0.2, 0.8, 0.7],
        "table_html": TABLE_A,
        "table_cells_source": TABLE_CELLS_SOURCE_UNPOSITIONED,
        "table_cells_confidence": TABLE_CELLS_CONFIDENCE_LOW,
        "table_cells_layout_status": TABLE_CELLS_LAYOUT_UNUSABLE,
    }]

    enriched, stats = enrich_graph_nodes_table_cells(nodes)

    assert stats["enriched"] == 1
    assert enriched[0]["table_cells_source"] == "estimated"
    assert "table_cells_confidence" not in enriched[0]
    assert "table_cells_layout_status" not in enriched[0]
    assert all(cell["bbox"] is not None for cell in enriched[0]["table_cells"])


def test_recovered_tables_reach_full_pipeline_artifacts(monkeypatch, tmp_path) -> None:
    from docs_core import paths
    from docs_core.step04_structure import solo2json_pipeline

    monkeypatch.setenv("KNOWLEDGE_BASE_DIR", str(tmp_path))
    parsed_dir = paths.get_parsed_dir("lib", "doc-tables")
    raw_dir = parsed_dir / "mineru_raw"
    raw_dir.mkdir(parents=True)
    # The writer requires the extracted Markdown to exist before structure runs.
    (parsed_dir / "content.md").write_text("# pending structure\n", encoding="utf-8")
    _write_json(
        raw_dir / "content_list_v2.json",
        [
            [_v2_table("", caption="Table 1")],
            [_v2_table(TABLE_B, caption="Table 2")],
        ],
    )
    _write_json(
        raw_dir / "middle.json",
        {"pdf_info": [
            _middle_page(
                _middle_table(TABLE_A, caption="Table 1"),
                page_idx=0,
                preproc_only=True,
            ),
            _middle_page(page_idx=1),
        ]},
    )

    result = build_structured_from_rawfiles(
        parsed_dir=parsed_dir,
        doc_id="doc-tables",
        doc_name="tables.pdf",
        options={"use_llm": False},
    )
    tables = [node for node in result.nodes if node.get("block_type") == "table"]
    assert len(tables) == 2
    first, second = tables
    assert first["table_html"] == TABLE_A
    assert first["table_html_source"] == SOURCE_MIDDLE_PREPROC
    assert first["table_html_recovered"] is True
    assert "Dredging | 120" in first["plain_text"]
    assert second["table_html"] == TABLE_B
    assert second["table_html_source"] == SOURCE_CONTENT_LIST_V2
    assert second["table_html_recovered"] is False
    assert "Channel | Approved" in second["plain_text"]
    assert result.stats["table_html_recovery"] == {
        "total_tables": 2,
        "recovered": 1,
        "unrecovered": 0,
        "by_source": {SOURCE_MIDDLE_PREPROC: 1, SOURCE_CONTENT_LIST_V2: 1},
    }

    result.nodes, semantic_stats = enrich_graph_nodes_table_semantics(result.nodes)
    result.nodes, cells_stats = enrich_graph_nodes_table_cells(result.nodes)
    assert semantic_stats == {"total_tables": 2, "enriched": 2, "skipped": 0}
    assert cells_stats == {"total_tables": 2, "enriched": 2, "skipped": 0}
    tables = [node for node in result.nodes if node.get("block_type") == "table"]
    for node in tables:
        assert node["table_html"] and node["plain_text"]
        assert node["table_semantics"] and node["table_cells"]

    result.stats.update({
        "nodes_count": len(result.nodes),
        "edges_count": len(result.edges),
        "derived_rows": [],
    })
    solo2json_pipeline._save_doc_blocks_graph("lib", "doc-tables", result)
    saved_nodes = [
        json.loads(line)
        for line in paths.get_graph_jsonl_path("lib", "doc-tables").read_text(
            encoding="utf-8"
        ).splitlines()
        if line.strip()
    ]
    saved_tables = [node for node in saved_nodes if node.get("block_type") == "table"]
    assert [node["table_html"] for node in saved_tables] == [TABLE_A, TABLE_B]
    assert all(node["plain_text"] and node["table_cells"] for node in saved_tables)
    markdown = paths.get_parsed_markdown_path("lib", "doc-tables").read_text(encoding="utf-8")
    for expected in ("Dredging", "120", "Channel", "Approved"):
        assert expected in markdown


def test_raw_markdown_recovery_reaches_full_pipeline_without_positions(monkeypatch, tmp_path) -> None:
    from docs_core import paths
    from docs_core.step04_structure import solo2json_pipeline

    monkeypatch.setenv("KNOWLEDGE_BASE_DIR", str(tmp_path))
    parsed_dir = paths.get_parsed_dir("lib", "doc-raw-table")
    raw_dir = parsed_dir / "mineru_raw"
    raw_dir.mkdir(parents=True)
    (parsed_dir / "content.md").write_text("# pending structure\n", encoding="utf-8")
    # content_list_v2 只留下空表与倒置 bbox；真实表格正文只存在于原始 Markdown。
    _write_json(
        raw_dir / "content_list_v2.json",
        [[_v2_table("", caption="Table 3", bbox=[900, 700, 100, 200])]],
    )
    (raw_dir / "content.md").write_text(f"# Table 3\n{TABLE_C}\n", encoding="utf-8")
    _write_json(raw_dir / "middle.json", {"pdf_info": []})

    result = build_structured_from_rawfiles(
        parsed_dir=parsed_dir,
        doc_id="doc-raw-table",
        doc_name="raw-table.pdf",
        options={"use_llm": False},
    )
    tables = [node for node in result.nodes if node.get("block_type") == "table"]
    assert len(tables) == 1
    assert tables[0]["table_html"] == TABLE_C
    assert tables[0]["table_html_source"] == SOURCE_RAW_MARKDOWN
    assert tables[0]["table_html_recovered"] is True
    assert "Marker | Recovered" in tables[0]["plain_text"]
    assert result.stats["table_html_recovery"] == {
        "total_tables": 1,
        "recovered": 1,
        "unrecovered": 0,
        "by_source": {SOURCE_RAW_MARKDOWN: 1},
    }

    result.nodes, semantic_stats = enrich_graph_nodes_table_semantics(result.nodes)
    result.nodes, cells_stats = enrich_graph_nodes_table_cells(result.nodes)
    assert semantic_stats == {"total_tables": 1, "enriched": 1, "skipped": 0}
    assert cells_stats == {"total_tables": 1, "enriched": 1, "skipped": 0}
    table = [node for node in result.nodes if node.get("block_type") == "table"][0]
    assert table["table_semantics"]
    # 倒置 bbox 不能用于还原版式：仍保留完整单元格文字与网格，并明确声明降级。
    assert table["table_cells_source"] == TABLE_CELLS_SOURCE_UNPOSITIONED
    assert table["table_cells_confidence"] == TABLE_CELLS_CONFIDENCE_LOW
    assert table["table_cells_layout_status"] == TABLE_CELLS_LAYOUT_UNUSABLE
    assert [cell["text"] for cell in table["table_cells"]] == [
        "Item", "Note", "Marker", "Recovered",
    ]
    assert all(cell["bbox"] is None for cell in table["table_cells"])

    result.stats.update({
        "nodes_count": len(result.nodes),
        "edges_count": len(result.edges),
        "derived_rows": [],
    })
    solo2json_pipeline._save_doc_blocks_graph("lib", "doc-raw-table", result)
    saved = [
        json.loads(line)
        for line in paths.get_graph_jsonl_path("lib", "doc-raw-table").read_text(
            encoding="utf-8"
        ).splitlines()
        if line.strip()
    ]
    saved_table = [node for node in saved if node.get("block_type") == "table"][0]
    assert saved_table["table_html"] == TABLE_C
    assert saved_table["table_cells_confidence"] == TABLE_CELLS_CONFIDENCE_LOW
    assert saved_table["table_cells"][-1]["text"] == "Recovered"
    markdown = paths.get_parsed_markdown_path("lib", "doc-raw-table").read_text(encoding="utf-8")
    assert "Marker" in markdown and "Recovered" in markdown
