from docs_core.step04_structure.shared.table_cells import (
    parse_table_grid,
    table_html_to_plain_text,
)
from docs_core.step04_structure.shared.table_normalization import (
    TABLE_NORMALIZATION_VERSION,
    normalize_graph_nodes_table_continuations,
)


def _html(rows: list[tuple[str, ...]]) -> str:
    return "<table>" + "".join(
        "<tr>" + "".join(f"<td>{text}</td>" for text in row) + "</tr>"
        for row in rows
    ) + "</table>"


def _node(uid: str, page: int, rows: list[tuple[str, ...]]) -> dict:
    html = _html(rows)
    return {
        "id": uid,
        "page_idx": page,
        "block_type": "table",
        "table_html": html,
        "content_json": {"html": html},
        "plain_text": table_html_to_plain_text(html),
    }


def test_continuation_suffix_is_trimmed_and_all_canonical_views_rebuilt() -> None:
    prefix = [("Header", "Value"), ("Alpha", "1")]
    suffix = [("Beta", "2"), ("Gamma", "3")]
    parent = _node("doc:5:1", 5, prefix + suffix)
    parent["table_cells"] = [{"row": 3, "col": 0, "text": "Gamma"}]
    parent["table_cells_unpositioned_nonempty_count"] = 1
    parent["table_semantics"] = {"stale": True}
    child = _node("doc:6:1", 6, suffix)

    out, stats = normalize_graph_nodes_table_continuations([parent, child])

    trimmed = out[0]
    assert stats["version"] == TABLE_NORMALIZATION_VERSION
    assert stats["normalized_nodes"] == 1
    assert stats["trimmed_rows"] == 2
    assert stats["trimmed_cells"] == 4
    assert stats["trimmed_nonempty_cells"] == 4
    assert stats["continuations"] == [{
        "parent_uid": "doc:5:1",
        "owner_uids": ["doc:6:1"],
        "removed_rows": 2,
    }]
    meta = trimmed["table_continuation_normalization"]
    assert meta["original_row_count"] == 4
    assert meta["normalized_row_count"] == 2
    assert meta["removed_row_count"] == 2
    assert meta["removed_cell_count"] == 4
    assert meta["owner_uids"] == ["doc:6:1"]
    assert parse_table_grid(trimmed["table_html"])["rows_count"] == 2
    assert trimmed["content_json"]["html"] == trimmed["table_html"]
    assert trimmed["plain_text"] == table_html_to_plain_text(trimmed["table_html"])
    assert "Alpha" in trimmed["plain_text"] and "Beta" not in trimmed["plain_text"]
    assert "stale" not in trimmed["table_semantics"]
    # 语义摘要按表头之外的数据行计数；旧的四行表会是 3，重建后的两行表是 1。
    assert trimmed["table_semantics"]["table_meta"]["row_count"] == 1
    assert "table_cells" not in trimmed
    assert "table_cells_unpositioned_nonempty_count" not in trimmed
    assert out[1]["table_html"] == child["table_html"]


def test_multiple_adjacent_owners_with_different_column_counts_form_one_suffix() -> None:
    prefix = [("Root",), ("Chapter", "I")]
    first_suffix = [("Note", "A"), ("Note", "B")]
    second_suffix = [("Ref", "X", "Y")]
    parent = _node("doc:9:1", 9, prefix + first_suffix + second_suffix)
    first = _node("doc:10:1", 10, first_suffix)
    second = _node("doc:11:1", 11, second_suffix)
    assert parse_table_grid(parent["table_html"])["cols_count"] == 3
    assert parse_table_grid(first["table_html"])["cols_count"] == 2
    assert parse_table_grid(second["table_html"])["cols_count"] == 3

    out, stats = normalize_graph_nodes_table_continuations([parent, first, second])

    assert stats["normalized_nodes"] == 1
    assert stats["trimmed_rows"] == 3
    assert stats["continuations"] == [{
        "parent_uid": "doc:9:1",
        "owner_uids": ["doc:10:1", "doc:11:1"],
        "removed_rows": 3,
    }]
    assert parse_table_grid(out[0]["table_html"])["rows_count"] == 2
    assert out[1]["table_html"] == first["table_html"]
    assert out[2]["table_html"] == second["table_html"]


def test_repeated_template_on_non_adjacent_page_is_not_trimmed() -> None:
    parent_rows = [("Preamble", "Value"), ("Gamma", "3"), ("Delta", "4")]
    parent = _node("doc:5:1", 5, parent_rows)
    unrelated = _node("doc:8:1", 8, parent_rows[-2:])

    out, stats = normalize_graph_nodes_table_continuations([parent, unrelated])

    assert stats["normalized_nodes"] == 0
    assert stats["trimmed_rows"] == 0
    assert out[0]["table_html"] == parent["table_html"]
    assert out[1]["table_html"] == unrelated["table_html"]


def test_rows_matching_only_in_the_middle_do_not_trim_trailing_content() -> None:
    parent = _node("doc:5:1", 5, [
        ("Alpha", "1"),
        ("Beta", "2"),
        ("Gamma", "3"),
        ("Tail", "4"),
    ])
    child = _node("doc:6:1", 6, [("Beta", "2"), ("Gamma", "3")])

    out, stats = normalize_graph_nodes_table_continuations([parent, child])

    assert stats["normalized_nodes"] == 0
    assert out[0]["table_html"] == parent["table_html"]


def test_continuation_normalization_is_idempotent() -> None:
    parent = _node("doc:5:1", 5, [("A", "B"), ("C", "D"), ("E", "F")])
    child = _node("doc:6:1", 6, [("E", "F")])

    once, first_stats = normalize_graph_nodes_table_continuations([parent, child])
    twice, second_stats = normalize_graph_nodes_table_continuations(once)

    assert first_stats["normalized_nodes"] == 1
    assert second_stats["normalized_nodes"] == 0
    assert second_stats["trimmed_rows"] == 0
    assert twice[0]["table_html"] == once[0]["table_html"]
    assert twice[0]["table_continuation_normalization"] == once[0]["table_continuation_normalization"]
