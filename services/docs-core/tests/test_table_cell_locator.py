from docs_core.step04_structure.shared import table_cell_locator as locator


def _cell(text: str, col: int, row: int = 0) -> dict:
    return {
        "row": row,
        "col": col,
        "rowspan": 1,
        "colspan": 1,
        "text": text,
        "tokens": locator._tokens(text),
    }


def _line(text: str, box: list[float]) -> dict:
    return {"text": text, "tokens": locator._tokens(text), "box": box}


def test_normalize_ocr_lines_uses_original_page_geometry() -> None:
    payload = {
        "result": {
            "layoutParsingResults": [
                {
                    "prunedResult": {
                        "width": 1000,
                        "height": 2000,
                        "overall_ocr_res": {
                            "rec_texts": ["NA", "Header"],
                            "rec_boxes": [[100, 200, 200, 240], [10, 20, 50, 40]],
                        },
                    }
                }
            ]
        }
    }

    lines = locator.normalize_ocr_lines(payload, page_idx=3)

    assert [line["text"] for line in lines] == ["Header", "NA"]
    assert lines[0]["box"] == [0.01, 0.01, 0.05, 0.02]
    assert lines[1]["box"] == [0.1, 0.1, 0.2, 0.12]


def test_ocr_line_must_fit_one_canonical_cell() -> None:
    cells = [
        _cell("Document Download/Sale Start Date", 0),
        _cell("01-Apr-2026 04:00 PM", 1),
    ]
    merged_line = _line(
        "Document Download/Sale Start Date 01-Apr-2026 04:00 PM",
        [0.1, 0.2, 0.5, 0.22],
    )

    # 一条 OCR 线跨了两个规范格，又没有词级真实坐标；不能按字数切分伪造框。
    result = locator._distribute_ocr_lines(cells, [merged_line], {}, {})

    assert result == {}


def test_ocr_repeated_text_is_not_guessed_by_approximate_column() -> None:
    cells = [_cell("Clarification Start Date", 0), _cell("NA", 1), _cell("Clarification End Date", 2), _cell("NA", 3)]
    na_line = _line("NA", [0.7, 0.1, 0.72, 0.11])

    result = locator._distribute_ocr_lines(cells, [na_line], {}, {})

    assert result == {}


def test_ocr_complete_repeated_value_row_is_ordered_by_real_line_boxes() -> None:
    cells = [
        _cell("Clarification Start Date", 0),
        _cell("NA", 1),
        _cell("Clarification End Date", 2),
        _cell("NA", 3),
    ]
    right_na = _line("NA", [0.7, 0.1, 0.72, 0.11])
    left_na = _line("NA", [0.35, 0.102, 0.37, 0.112])

    result = locator._distribute_ocr_lines(cells, [right_na, left_na], {}, {})

    assert result[1] == (left_na["box"], "ocr_line", 1.0)
    assert result[3] == (right_na["box"], "ocr_line", 1.0)


def test_ocr_multiline_cell_unions_only_its_real_line_boxes() -> None:
    cells = [
        _cell("Extension of Due date for bid submission", 0),
        _cell("06-Jul-2026 05:36 PM", 1),
    ]
    lines = [
        _line("Extension of Due date for bid", [0.1, 0.1, 0.3, 0.12]),
        _line("06-Jul-2026 05:36 PM", [0.5, 0.1, 0.7, 0.12]),
        _line("submission", [0.1, 0.12, 0.2, 0.14]),
    ]

    result = locator._distribute_ocr_lines(cells, lines, {}, {})

    assert result[0] == ([0.1, 0.1, 0.3, 0.14], "ocr_line", 1.0)
    assert result[1] == ([0.5, 0.1, 0.7, 0.12], "ocr_line", 1.0)


def test_ocr_match_normalizes_spacing_and_punctuation_without_changing_box() -> None:
    cells = [
        _cell("01-Apr-2026 04:00 PM", 0),
        _cell("15-Sep-2026 03:00 PM", 1),
        _cell("Extension of Due date for bid submission", 2),
    ]
    lines = [
        _line("01-Apr-202604:00PM", [0.1, 0.1, 0.3, 0.12]),
        _line("15-Sep-2026 03:00PM", [0.4, 0.1, 0.6, 0.12]),
        _line("Extensionof Due date forbid", [0.65, 0.1, 0.8, 0.12]),
        _line("submission", [0.65, 0.12, 0.7, 0.14]),
    ]

    result = locator._distribute_ocr_lines(cells, lines, {}, {})

    assert result[0] == ([0.1, 0.1, 0.3, 0.12], "ocr_line", 1.0)
    assert result[1] == ([0.4, 0.1, 0.6, 0.12], "ocr_line", 1.0)
    assert result[2] == ([0.65, 0.1, 0.8, 0.14], "ocr_line", 1.0)


def test_ocr_exact_value_wins_over_longer_cell_containing_same_token() -> None:
    cells = [
        _cell("1", 0),
        _cell("Tendernotice_1.pdf", 1),
        _cell("ATTACHMENT-1", 2),
    ]
    serial = _line("1", [0.1, 0.1, 0.12, 0.12])
    filename = _line("Tendernotice_1.pdf", [0.3, 0.1, 0.5, 0.12])
    attachment = _line("ATTACHMENT-1", [0.7, 0.1, 0.85, 0.12])

    result = locator._distribute_ocr_lines(cells, [serial, filename, attachment], {}, {})

    assert result[0][0] == serial["box"]
    assert result[1][0] == filename["box"]
    assert result[2][0] == attachment["box"]


def test_ocr_partial_multiline_match_is_not_positioned() -> None:
    cells = [_cell("Extension of Due date for bid submission", 0), _cell("Corri7.pdf", 1)]
    only_first_line = _line("Extension of Due date for bid", [0.1, 0.1, 0.3, 0.12])

    result = locator._distribute_ocr_lines(cells, [only_first_line], {}, {})

    assert result == {}


def test_ocr_short_incidental_token_overlap_is_not_positioned() -> None:
    cells = [
        _cell("This is a very long canonical description with many specific words", 0),
        _cell("Another long canonical value that belongs to the second column", 1),
    ]
    incidental = _line("value", [0.5, 0.1, 0.55, 0.12])

    # 即便这个词碰巧只出现在一个规范格中，也只覆盖很小一部分，不足以定位整格。
    result = locator._distribute_ocr_lines(cells, [incidental], {}, {})

    assert result == {}


def test_ocr_single_cell_row_uses_row_alignment_score() -> None:
    grid = locator.parse_table_grid(
        "<table><tr><td>Critical Dates</td></tr>"
        "<tr><td>Alpha</td><td>Beta</td></tr></table>"
    )
    lines = [
        _line("Critical Dates", [0.1, 0.1, 0.3, 0.12]),
        _line("Alpha", [0.1, 0.2, 0.2, 0.22]),
        _line("Beta", [0.5, 0.2, 0.6, 0.22]),
    ]

    located = locator._locate_ocr_table({"bbox": [0, 0, 1, 1]}, grid, lines)

    assert located[(0, 0)]["method"] == "ocr_row"
    assert located[(0, 0)]["confidence"] <= 1.0
    assert located[(1, 0)]["method"] == "ocr_line"
    assert located[(1, 1)]["method"] == "ocr_line"
    assert "ocr_split" not in {hit["method"] for hit in located.values()}


def _word(text: str, x0: float, y0: float, x1: float, y1: float) -> tuple:
    return (x0, y0, x1, y1, text, 0, 0, 0)


def test_pdf_word_residuals_recover_split_subheadings_in_one_physical_cell() -> None:
    cells = [
        {"row": 0, "col": 3, "text": "Clause"},
        {"row": 2, "col": 1, "text": "3.6.5.5 Fill Quality Requirements"},
        {"row": 3, "col": 1, "text": "3.6.6.3. Test and Equipment Details"},
        {"row": 4, "col": 1, "text": "Section II B 12. Detailed Scope of work"},
    ]
    words = [
        _word("Clause", 170, 300, 210, 312),
        # 已交付的大物理格内有同样标题，但它已占用，不能拿来重复定位。
        _word("3.6.5.5", 360, 360, 400, 372),
        _word("Fill", 405, 360, 430, 372),
        _word("Quality", 435, 360, 480, 372),
        _word("Requirements", 485, 360, 560, 372),
        # 同一合并物理格左栏内实际被规范表拆出的三个小标题。
        _word("3.6.5.5", 150, 360, 190, 372),
        _word("Fill", 195, 360, 220, 372),
        _word("Quality", 225, 360, 270, 372),
        _word("Requirements", 275, 360, 350, 372),
        _word("3.6.6.3.", 150, 400, 190, 412),
        _word("Test", 195, 400, 220, 412),
        _word("and", 225, 400, 245, 412),
        _word("Equipment", 250, 400, 300, 412),
        _word("Details", 305, 400, 350, 412),
        _word("Section", 150, 430, 170, 442),
        _word("II", 172, 430, 180, 442),
        _word("B", 182, 430, 190, 442),
        _word("12.", 192, 430, 205, 442),
        _word("Detailed", 207, 430, 228, 442),
        _word("Scope", 230, 430, 250, 442),
        _word("of", 252, 430, 258, 442),
        _word("work", 260, 430, 280, 442),
    ]
    occupied = [[0.35, 0.35, 0.53, 0.70]]

    result = locator._locate_pdf_word_residuals(
        words,
        page_width=1000,
        page_height=1000,
        canonical_cells=cells,
        occupied_boxes=occupied,
        positioned_keys={(0, 3)},
    )

    assert set(result) == {(2, 1), (3, 1), (4, 1)}
    assert result[(2, 1)] == {
        "bbox": [0.15, 0.36, 0.35, 0.372],
        "score": 1.0,
        "method": "pdf_word_run",
    }
    assert result[(3, 1)]["bbox"] == [0.15, 0.4, 0.35, 0.412]
    assert result[(4, 1)]["bbox"] == [0.15, 0.43, 0.28, 0.442]


def test_pdf_word_residuals_reject_repeated_or_already_occupied_text() -> None:
    cells = [{"row": 1, "col": 0, "text": "Corrigendum:12"}]
    repeated = [
        _word("Corrigendum:12", 100, 100, 180, 112),
        _word("Corrigendum:12", 100, 300, 180, 312),
    ]

    assert locator._locate_pdf_word_residuals(
        repeated,
        page_width=1000,
        page_height=1000,
        canonical_cells=cells,
        occupied_boxes=[],
    ) == {}
    assert locator._locate_pdf_word_residuals(
        repeated[1:],
        page_width=1000,
        page_height=1000,
        canonical_cells=cells,
        occupied_boxes=[[0.08, 0.28, 0.2, 0.34]],
    ) == {}


def test_ocr_ambiguous_labels_are_not_assembled_across_columns() -> None:
    cells = [_cell("EMD Payable To", 4), _cell("EMD Payable At", 6)]
    lines = [
        _line("EMD Payable", [0.688, 0.720, 0.776, 0.734]),
        _line("EMD Payable", [0.504, 0.720, 0.592, 0.733]),
        _line("To", [0.503, 0.732, 0.525, 0.745]),
        _line("At", [0.686, 0.732, 0.709, 0.746]),
    ]

    # 两列的 "EMD Payable" 文字相同。若只按字符集合覆盖，可能把右列的
    # "EMD Payable" 与左列的 "To" 拼成一个跨列框，或把左右尾词互换。
    # 没有词级真实框时，这种全局最优分配也不能作为定位证据。
    result = locator._distribute_ocr_lines(cells, lines, {}, {})

    assert result == {}


def test_ocr_severely_overlapping_line_boxes_are_not_positioned() -> None:
    cells = [
        _cell("22-Jun-2026 08:05 PM", 2),
        _cell("Corr.pdf", 3),
    ]
    lines = [
        _line("22-Jun-2026 08:05 PM", [0.460784, 0.320076, 0.690359, 0.333333]),
        _line("Corr.pdf", [0.620915, 0.318182, 0.672386, 0.333965]),
    ]

    # 文本能各自匹配，但发布日期框横跨到了文档名格。几何冲突无法仅靠
    # ocr_line 字符覆盖发现；两个冲突框都不得作为格级定位证据。
    result = locator._distribute_ocr_lines(cells, lines, {}, {})

    assert result == {}


def test_vector_outline_binds_a_fully_matched_physical_row(monkeypatch) -> None:
    # OCR 多识别了一个词不能把整行打散：整行 token 相似度足够，且两个规范格
    # 与两个真实闭合格的左右形状一致，按阅读顺序绑定，绝不从 OCR 行盒裁格。
    rects = [
        [0.10, 0.10, 0.30, 0.16],
        [0.30, 0.10, 0.55, 0.16],
    ]
    monkeypatch.setattr(locator, "_vector_rule_rects", lambda page: rects)
    grid = {"cells": [
        _cell("Corrigendum Title", 0, 0),
        _cell("Corrigendum Description", 1, 0),
    ]}
    lines = [
        _line("Corrigendum Title", [0.11, 0.12, 0.28, 0.14]),
        _line("Corrigendum Description extra", [0.31, 0.12, 0.54, 0.14]),
    ]
    result, meta = locator._locate_vector_outline_table({}, grid, object(), lines)
    assert meta == {
        "physical_cells": 2,
        "logical_row_limit": 1,
        "matched_cells": 2,
        "physical_bands": 1,
        "matched_bands": 1,
    }
    assert set(result) == {(0, 0), (0, 1)}
    assert result[(0, 0)]["method"] == "vector_cell"
    assert result[(0, 0)]["bbox"] == rects[0]
    assert result[(0, 1)]["bbox"] == rects[1]
    assert abs(result[(0, 0)]["confidence"] - 8 / 9) < 0.001


def test_vector_outline_cell_boxes_are_normalized_and_non_degenerate(monkeypatch) -> None:
    rects = [[0.1, 0.2, 0.4, 0.23], [0.4, 0.2, 0.8, 0.23]]
    monkeypatch.setattr(locator, "_vector_rule_rects", lambda page: rects)
    grid = {"cells": [_cell("A", 0, 0), _cell("B", 1, 0)]}
    lines = [
        _line("A", [0.11, 0.205, 0.12, 0.22]),
        _line("B", [0.41, 0.205, 0.42, 0.22]),
    ]
    result, _ = locator._locate_vector_outline_table({}, grid, object(), lines)
    assert set(result) == {(0, 0), (0, 1)}
    for hit in result.values():
        box = hit["bbox"]
        assert all(isinstance(v, float) and v == v and abs(v) != float("inf") for v in box)
        assert 0 <= box[0] < box[2] <= 1 and 0 <= box[1] < box[3] <= 1


def test_vector_duplicate_labels_pair_in_reading_order(monkeypatch) -> None:
    # 转曲页会反复出现相同表头。两个物理行按阅读顺序分别绑定两个规范行。
    rects = [
        [0.10, 0.10, 0.30, 0.14],
        [0.10, 0.30, 0.30, 0.34],
    ]
    monkeypatch.setattr(locator, "_vector_rule_rects", lambda page: rects)
    grid = {"cells": [_cell("NA", 0, 0), _cell("NA", 0, 1)]}
    lines = [
        _line("NA", [0.11, 0.31, 0.13, 0.33]),
        _line("NA", [0.11, 0.11, 0.13, 0.13]),
    ]
    result, meta = locator._locate_vector_outline_table({}, grid, object(), lines)
    assert meta == {
        "physical_cells": 2,
        "logical_row_limit": 2,
        "matched_cells": 2,
        "physical_bands": 2,
        "matched_bands": 2,
    }
    assert result[(0, 0)]["bbox"] == rects[0]
    assert result[(1, 0)]["bbox"] == rects[1]


def test_vector_row_alignment_keeps_fused_ocr_date_in_its_own_row(monkeypatch) -> None:
    """真实转曲页曾把上行日期配到后面同一日期：整行上下文必须压过全局文本贪心。"""
    rects = [
        [0.10, 0.10, 0.30, 0.13],
        [0.30, 0.10, 0.55, 0.13],
        [0.10, 0.20, 0.30, 0.23],
        [0.30, 0.20, 0.55, 0.23],
    ]
    monkeypatch.setattr(locator, "_vector_rule_rects", lambda page: rects)
    grid = {"cells": [
        _cell("Publish Date", 0, 0),
        _cell("01-Apr-2026 04:00 PM", 1, 0),
        _cell("Publish Date", 0, 1),
        _cell("01-Apr-2026 04:00 PM", 1, 1),
    ]}
    lines = [
        _line("Publish Date", [0.11, 0.11, 0.20, 0.12]),
        # OCR 把日期中的数字粘在一起（token 与规范文本不完全相等），但整行相似度仍够。
        _line("01-Apr-202604:00PM", [0.31, 0.11, 0.45, 0.12]),
        _line("Publish Date", [0.11, 0.21, 0.20, 0.22]),
        _line("01-Apr-2026 04:00 PM", [0.31, 0.21, 0.45, 0.22]),
    ]
    result, meta = locator._locate_vector_outline_table({}, grid, object(), lines)
    assert meta["matched_cells"] == 4
    assert meta["matched_bands"] == 2
    assert result[(0, 1)]["bbox"] == rects[1]
    assert result[(1, 1)]["bbox"] == rects[3]
    # 两格日期文本相同，但分别来自各自的物理行；不允许把两行都绑到较晚或同一个框。
    assert result[(0, 1)]["bbox"] != result[(1, 1)]["bbox"]
    assert result[(0, 1)]["score"] < result[(1, 1)]["score"]


def test_vector_singleton_logical_row_is_union_of_its_real_rectangles(monkeypatch) -> None:
    """MinerU 把 label/value 合成一个 colspan 格时，框是两真实格的并集而非字数猜框。"""
    rects = [
        [0.10, 0.10, 0.40, 0.14],
        [0.40, 0.10, 0.90, 0.14],
    ]
    monkeypatch.setattr(locator, "_vector_rule_rects", lambda page: rects)
    grid = {"cells": [_cell("Tender ID : 2026_MoS_904219_1", 0, 0)]}
    lines = [
        _line("Tender ID :", [0.11, 0.11, 0.20, 0.13]),
        _line("2026_MoS_904219_1", [0.41, 0.11, 0.55, 0.13]),
    ]
    result, meta = locator._locate_vector_outline_table({}, grid, object(), lines)
    assert meta["matched_cells"] == 1
    assert result[(0, 0)]["method"] == "vector_cell"
    assert result[(0, 0)]["bbox"] == [0.10, 0.10, 0.90, 0.14]


def test_vector_unmatched_row_shape_stays_unpositioned(monkeypatch) -> None:
    """行文本像但逻辑格数和真实闭合格数无法一一解释时，不能猜哪三个框分给两格。"""
    rects = [
        [0.10, 0.10, 0.20, 0.14],
        [0.20, 0.10, 0.30, 0.14],
        [0.30, 0.10, 0.40, 0.14],
    ]
    monkeypatch.setattr(locator, "_vector_rule_rects", lambda page: rects)
    grid = {"cells": [_cell("Alpha", 0, 0), _cell("Beta", 1, 0)]}
    lines = [
        _line("Alpha", [0.11, 0.11, 0.18, 0.13]),
        _line("Beta", [0.21, 0.11, 0.28, 0.13]),
        _line("Gamma", [0.31, 0.11, 0.38, 0.13]),
    ]
    result, meta = locator._locate_vector_outline_table({}, grid, object(), lines)
    assert result == {}
    assert meta["matched_cells"] == 0
    assert meta["matched_bands"] == 0


def test_vector_semiglobal_alignment_prefers_earlier_physical_copy(monkeypatch) -> None:
    """规范表尾附加了一份整页重复副本；物理页上的行应绑首次出现的早行。"""
    rects = [
        [0.10, 0.10, 0.90, 0.14],
        [0.10, 0.20, 0.90, 0.24],
    ]
    monkeypatch.setattr(locator, "_vector_rule_rects", lambda page: rects)
    grid = {"cells": [
        _cell("Alpha", 0, 0),
        _cell("Beta", 0, 1),
        _cell("Alpha", 0, 2),
        _cell("Beta", 0, 3),
    ]}
    lines = [
        _line("Alpha", [0.11, 0.11, 0.30, 0.13]),
        _line("Beta", [0.11, 0.21, 0.30, 0.23]),
    ]
    result, meta = locator._locate_vector_outline_table({}, grid, object(), lines)
    assert set(result) == {(0, 0), (1, 0)}
    assert meta["logical_row_limit"] == 2
    # 后面的规范重复行不属于本页，不能反过来抢占更早的行。
    assert result[(0, 0)]["bbox"] == rects[0]
    assert result[(1, 0)]["bbox"] == rects[1]


def test_ocr_config_is_enabled_by_default_and_can_be_disabled_explicitly() -> None:
    assert locator.TableCellOcrConfig.from_env({}).enabled is True
    assert locator.TableCellOcrConfig.from_env({"DOCS_TABLE_OCR_ENABLED": "true"}).enabled is True
    for value in ("0", "false", "NO", " off "):
        config = locator.TableCellOcrConfig.from_env({"DOCS_TABLE_OCR_ENABLED": value})
        assert config.enabled is False


def test_ocr_suffix_alignment_does_not_let_later_duplicate_consume_heading(monkeypatch) -> None:
    grid = locator.parse_table_grid(
        "<table><tr><td>Alpha</td></tr><tr><td>Beta</td></tr>"
        "<tr><td>Details Before Corrigendum</td></tr><tr><td>Gamma</td></tr>"
        "<tr><td>Details Before Corrigendum</td></tr></table>"
    )
    heading = _line("Details Before Corrigendum", [0.1, 0.3, 0.3, 0.32])
    gamma = _line("Gamma", [0.1, 0.4, 0.2, 0.42])

    result = locator._locate_ocr_table(
        {"bbox": [0, 0, 1, 1]}, grid, [heading, gamma], row_start=2, row_end=4
    )

    assert set(result) == {(2, 0), (3, 0)}
    assert result[(2, 0)]["method"] == "ocr_row"
    assert result[(2, 0)]["bbox"] == heading["box"]


def _row_grid_html(rows: list[list[str]]) -> str:
    return "<table>" + "".join(
        "<tr>" + "".join(f"<td>{text}</td>" for text in row) + "</tr>"
        for row in rows
    ) + "</table>"


def test_vector_outline_cross_page_suffix_keeps_real_cell_pages(monkeypatch, tmp_path) -> None:
    class FakeDocument:
        def __len__(self) -> int:
            return 2

        def __getitem__(self, index: int) -> str:
            return f"page-{index}"

        def close(self) -> None:
            return None

    class FakeOcr:
        config = type("Config", (), {"enabled": True})()

        def lines_for_page(self, document, pdf_path, page_idx: int):
            return lines_by_page[page_idx]

    rows = [
        ["Alpha", "Bravo"],
        ["Charlie", "Delta"],
        ["Echo", "Foxtrot"],
        ["Golf", "Hotel"],
    ]
    node = {
        "id": "doc:0:1",
        "block_type": "table",
        "page_idx": 0,
        "bbox": [0.05, 0.05, 0.95, 0.95],
        "table_html": _row_grid_html(rows),
    }
    rects_by_page = {
        "page-0": [
            [0.10, 0.10, 0.30, 0.15],
            [0.30, 0.10, 0.60, 0.15],
            [0.10, 0.20, 0.30, 0.25],
            [0.30, 0.20, 0.60, 0.25],
        ],
        "page-1": [
            [0.10, 0.30, 0.30, 0.35],
            [0.30, 0.30, 0.60, 0.35],
            [0.10, 0.40, 0.30, 0.45],
            [0.30, 0.40, 0.60, 0.45],
        ],
    }
    lines_by_page = {
        0: [
            _line("Alpha", [0.11, 0.11, 0.15, 0.14]),
            _line("Bravo", [0.31, 0.11, 0.35, 0.14]),
            _line("Charlie", [0.11, 0.21, 0.15, 0.24]),
            _line("Delta", [0.31, 0.21, 0.35, 0.24]),
        ],
        1: [
            _line("Echo", [0.11, 0.31, 0.15, 0.34]),
            _line("Foxtrot", [0.31, 0.31, 0.35, 0.34]),
            _line("Golf", [0.11, 0.41, 0.15, 0.44]),
            _line("Hotel", [0.31, 0.41, 0.35, 0.44]),
        ],
    }
    monkeypatch.setattr(locator.fitz, "open", lambda path: FakeDocument())
    monkeypatch.setattr(locator, "_page_text_words", lambda page: 0)
    monkeypatch.setattr(locator, "_vector_rule_rects", lambda page: rects_by_page[page])
    pdf_path = tmp_path / "fake.pdf"
    pdf_path.write_bytes(b"fake")

    updated, stats = locator.locate_graph_nodes_table_cells(
        [node], pdf_path=str(pdf_path), ocr_client=FakeOcr()
    )

    cells = updated[0]["table_cells"]
    assert [cell["page_idx"] for cell in cells] == [0, 0, 0, 0, 1, 1, 1, 1]
    assert all(cell["position_method"] == "vector_cell" for cell in cells)
    assert [cell["bbox"] for cell in cells] == (
        rects_by_page["page-0"] + rects_by_page["page-1"]
    )
    assert updated[0]["table_cells_physical_row_limit"] == 4
    assert updated[0]["table_cells_source"] == "vector"
    assert stats["positioned_nonempty_cells"] == 8
    assert stats["ocr_pages"] == 2


def test_vector_raster_rules_restore_closed_cells_including_narrow_column() -> None:
    """转曲页要从实际渲染的规则线恢复闭合格，不能漏掉较窄的 S.No 列。"""
    import fitz

    document = fitz.open()
    page = document.new_page(width=300, height=120)
    for y in (20, 40, 60, 80, 100):
        page.draw_line((20, y), (280, y), color=(0, 0, 0), width=1)
    # 第一列仅 18pt，4 倍栅格化后约 72px；旧的 80px 宽度门槛会漏掉它。
    for x in (20, 38, 100, 220, 280):
        page.draw_line((x, 20), (x, 100), color=(0, 0, 0), width=1)

    rects = locator._vector_raster_rule_rects(page)

    # 4 行 × 4 列：每行有一个窄格；所有框都来自页面真实画出的线。
    assert len(rects) == 16
    assert all(0 <= box[0] < box[2] <= 1 and 0 <= box[1] < box[3] <= 1 for box in rects)
    assert min(box[2] - box[0] for box in rects) < 0.07
    first_row = sorted(box for box in rects if box[1] < 0.2)
    assert len(first_row) == 4
    assert first_row == sorted(first_row, key=lambda box: box[0])


def test_vector_raster_rules_take_priority_over_incomplete_drawing_outlines(monkeypatch) -> None:
    raster = [[0.1, 0.2, 0.4, 0.25]]
    monkeypatch.setattr(locator, "_vector_raster_rule_rects", lambda page: raster)

    assert locator._vector_rule_rects(object()) == raster


def test_vector_anchor_resolves_one_contiguous_slice_of_a_packed_row(monkeypatch) -> None:
    """同高带内并排两组小表时，OCR 锚点只允许一个连续切片，不能任意切。"""
    rects = [
        [0.10, 0.10, 0.25, 0.15],
        [0.25, 0.10, 0.45, 0.15],
        [0.45, 0.10, 0.70, 0.15],
    ]
    monkeypatch.setattr(locator, "_vector_rule_rects", lambda page: rects)
    grid = {"cells": [_cell(text, col) for col, text in enumerate(["Alpha", "Bravo", "Charlie", "Delta"])]}
    lines = [
        _line("Bravo", [0.11, 0.11, 0.20, 0.13]),
        _line("Charlie", [0.27, 0.11, 0.40, 0.13]),
        _line("Delta", [0.47, 0.11, 0.65, 0.13]),
    ]
    # Charlie 的独立 OCR 行盒中心落在第二个物理闭合格内，只支持切片 [Bravo, Charlie, Delta]。
    anchors = {(0, 2): {"bbox": [0.27, 0.11, 0.40, 0.13], "method": "ocr_line"}}

    result, meta = locator._locate_vector_outline_table(
        {}, grid, object(), lines, ocr_anchors=anchors
    )

    assert set(result) == {(0, 1), (0, 2), (0, 3)}
    assert [result[(0, col)]["bbox"] for col in (1, 2, 3)] == rects
    assert meta["matched_bands"] == 1


def test_vector_anchor_does_not_reuse_one_rectangle_for_two_ocr_anchors() -> None:
    """漏画内部竖线的大矩形被两个锚点命中时，不能复制给两格伪装成精确坐标。"""
    union_rect = [0.24, 0.70, 0.63, 0.73]
    anchors = {
        (27, 1): {"bbox": [0.24, 0.706, 0.41, 0.731], "method": "ocr_line"},
        (27, 2): {"bbox": [0.46, 0.706, 0.59, 0.731], "method": "ocr_line"},
    }

    matched = locator._anchor_vector_rects([union_rect], anchors)

    assert matched == {}
    # 只有唯一归属的锚点才允许吸附到真实闭合格。
    single = {(0, 0): anchors[(27, 1)]}
    assert locator._anchor_vector_rects([union_rect], single) == {(0, 0): union_rect}


def test_vector_anchor_without_hits_never_guesses_a_slice(monkeypatch) -> None:
    rects = [
        [0.10, 0.10, 0.25, 0.15],
        [0.25, 0.10, 0.45, 0.15],
        [0.45, 0.10, 0.70, 0.15],
    ]
    monkeypatch.setattr(locator, "_vector_rule_rects", lambda page: rects)
    grid = {"cells": [_cell(text, col) for col, text in enumerate(["Alpha", "Bravo", "Charlie", "Delta"])]}
    lines = [
        _line("Bravo", [0.11, 0.11, 0.20, 0.13]),
        _line("Charlie", [0.27, 0.11, 0.40, 0.13]),
        _line("Delta", [0.47, 0.11, 0.65, 0.13]),
    ]
    # 锚点中心不属于任何物理闭合格：不能据此挑一个连续切片。
    anchors = {(0, 2): {"bbox": [0.90, 0.11, 0.95, 0.13], "method": "ocr_line"}}

    result, _ = locator._locate_vector_outline_table({}, grid, object(), lines, ocr_anchors=anchors)

    assert result == {}


def test_vector_unused_band_requires_exact_tokens_and_colspan(monkeypatch) -> None:
    """纵跨格用该行尚未定位的 token 多重集 + colspan 分区唯一恢复。"""
    rects = [
        [0.10, 0.10, 0.20, 0.15],
        [0.20, 0.10, 0.30, 0.15],
        [0.30, 0.10, 0.50, 0.15],
    ]
    monkeypatch.setattr(locator, "_vector_rule_rects", lambda page: rects)
    monkeypatch.setattr(locator, "_align_vector_rows", lambda rows, bands: ({}, 0))
    alpha = _cell("Alpha Beta", 0)
    alpha["colspan"] = 2
    bravo = _cell("Gamma", 1)
    grid = {"cells": [alpha, bravo]}
    lines = [
        _line("Alpha", [0.11, 0.11, 0.18, 0.13]),
        _line("Beta", [0.21, 0.11, 0.28, 0.13]),
        _line("Gamma", [0.31, 0.11, 0.48, 0.13]),
    ]

    result, _ = locator._locate_vector_outline_table({}, grid, object(), lines)

    assert set(result) == {(0, 0), (0, 1)}
    assert result[(0, 0)]["bbox"] == [0.10, 0.10, 0.30, 0.15]  # colspan=2：两个真实框的并集
    assert result[(0, 1)]["bbox"] == rects[2]
    assert all(hit["confidence"] == 1.0 and hit["method"] == "vector_cell" for hit in result.values())

    # colspan 与闭合格数不吻合时必须放弃整组，不能把 3 个框硬分给 1+1 两格。
    wrong_grid = {"cells": [_cell("Alpha Beta", 0), bravo]}
    rejected, _ = locator._locate_vector_outline_table({}, wrong_grid, object(), lines)
    assert rejected == {}


def test_vector_cross_page_ocr_suffix_only_accepts_real_top_lines(monkeypatch, tmp_path) -> None:
    """矢量长表仅剩表尾在下一页顶部时，用完整真实 OCR 行续接并保留页码。"""
    class FakeDocument:
        def __len__(self) -> int:
            return 2

        def __getitem__(self, index: int) -> str:
            return f"page-{index}"

        def close(self) -> None:
            return None

    class FakeOcr:
        config = type("Config", (), {"enabled": True})()

        def lines_for_page(self, document, pdf_path, page_idx: int):
            return lines_by_page[page_idx]

    rows = [
        ["Alpha", "Bravo"],
        ["Charlie", "Delta"],
        ["Echo", "Foxtrot"],
        ["Golf", "Hotel"],
    ]
    node = {
        "id": "doc:0:1",
        "block_type": "table",
        "page_idx": 0,
        "bbox": [0.05, 0.05, 0.95, 0.94],
        "table_html": _row_grid_html(rows),
    }
    first_page_rects = [
        [0.10, 0.10, 0.30, 0.15],
        [0.30, 0.10, 0.60, 0.15],
        [0.10, 0.20, 0.30, 0.25],
        [0.30, 0.20, 0.60, 0.25],
    ]
    lines_by_page = {
        0: [
            _line("Alpha", [0.11, 0.11, 0.15, 0.14]),
            _line("Bravo", [0.31, 0.11, 0.35, 0.14]),
            _line("Charlie", [0.11, 0.21, 0.15, 0.24]),
            _line("Delta", [0.31, 0.21, 0.35, 0.24]),
        ],
        1: [
            _line("Echo", [0.11, 0.05, 0.15, 0.07]),
            _line("Foxtrot", [0.31, 0.05, 0.35, 0.07]),
            _line("Golf", [0.11, 0.09, 0.15, 0.11]),
            _line("Hotel", [0.31, 0.09, 0.35, 0.11]),
        ],
    }
    monkeypatch.setattr(locator.fitz, "open", lambda path: FakeDocument())
    monkeypatch.setattr(locator, "_page_text_words", lambda page: 0)
    monkeypatch.setattr(
        locator,
        "_vector_rule_rects",
        lambda page: first_page_rects if page == "page-0" else [],
    )
    pdf_path = tmp_path / "fake.pdf"
    pdf_path.write_bytes(b"fake")

    updated, stats = locator.locate_graph_nodes_table_cells(
        [node], pdf_path=str(pdf_path), ocr_client=FakeOcr()
    )

    cells = updated[0]["table_cells"]
    assert [cell["page_idx"] for cell in cells] == [0, 0, 0, 0, 1, 1, 1, 1]
    assert [cell["text"] for cell in cells[4:]] == ["Echo", "Foxtrot", "Golf", "Hotel"]
    assert all(cell.get("bbox") is not None for cell in cells)
    assert all(cell["position_method"] in {"ocr_line", "ocr_row"} for cell in cells[4:])
    assert stats["positioned_nonempty_cells"] == 8
    assert stats["ocr_pages"] == 2
