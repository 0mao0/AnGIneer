"""table_sql 工具层（TableSqlAdapter）：错误透传自纠、items/cite 装配、开关面（2026-11-14 问表）。

HTTP 关断（client_from_env→None）走本地端口；假端口回放了 service 的三种载荷形态
（schema / result / 结构化错误）。终答守卫硬条件＝items[].text 非空 + metadata.cite
（agent_configs guard 只认这个），在此钉死。
"""
import pytest

from angineer_core import agent_tools, ports
from angineer_core.agent_tools import MarkerAllocator, TableSqlAdapter


@pytest.fixture()
def no_http(monkeypatch):
    import angineer_core.docs_retrieval_client as drc

    monkeypatch.setattr(drc, "client_from_env", lambda: None)
    yield
    ports.register_agent_search(table_sql=None)


def _tool(allocator=None):
    return TableSqlAdapter.table_sql(default_library_id="libA", marker_allocator=allocator)


def test_missing_table_id():
    result = _tool().handler()
    assert "table_id" in result.get("error", "")


def test_port_missing_degrades_to_tool_error(no_http):
    result = _tool().handler(table_id="t1")
    assert "端口未注册" in result.get("error", "") or "不可用" in result.get("error", "")


def test_structured_error_becomes_hint_carrying_tool_error(no_http, monkeypatch):
    def fake_port(table_id, sql="", library_id=None):
        return {"ok": False, "error_code": "unknown_column", "message": "列名不存在: 厚度",
                "hint": "可用列：强度等级、保护层厚度mm"}

    ports.register_agent_search(table_sql=fake_port)
    result = _tool().handler(table_id="t1", sql="SELECT 厚度 FROM t")
    err = result["error"]
    assert "unknown_column" in err and "保护层厚度mm" in err  # 自纠引导原样到模型


def test_schema_mode_passthrough(no_http):
    def fake_port(table_id, sql="", library_id=None):
        return {"ok": True, "mode": "schema", "table_id": table_id,
                "columns": [{"name": "强度等级", "type": "TEXT", "samples": ["C30"]}]}

    ports.register_agent_search(table_sql=fake_port)
    result = _tool().handler(table_id="t1")
    assert result["mode"] == "schema" and result["columns"][0]["name"] == "强度等级"
    assert "items" not in result  # 列目录不冒充证据


def test_result_mode_assembles_items_with_cites(no_http):
    def fake_port(table_id, sql="", library_id=None):
        return {
            "ok": True, "mode": "result", "table_id": table_id, "table_title": "保护层表",
            "doc_id": "doc-1", "page_start": 3, "executed_sql": "SELECT * FROM t LIMIT 2",
            "row_count": 2, "truncated": False,
            "rows": [
                {"序号": 1, "强度等级": "C30", "保护层厚度mm": 30.0},
                {"序号": 2, "强度等级": "C40", "保护层厚度mm": 25.0},
            ],
        }

    ports.register_agent_search(table_sql=fake_port)
    allocator = MarkerAllocator()
    result = _tool(allocator=allocator).handler(table_id="t1", sql="SELECT * FROM t")
    assert result["total"] == 2
    first = result["items"][0]
    assert first["metadata"]["cite"] == "Q1"  # 新前缀、同一 run 级 allocator
    assert "保护层厚度mm: 30.0" in first["text"] and "保护层表" in first["text"]
    assert len(result["evidences"]) == 2
    assert result["executed_sql"].endswith("LIMIT 2")


def test_truncated_adds_note(no_http):
    def fake_port(table_id, sql="", library_id=None):
        return {"ok": True, "mode": "result", "table_id": table_id, "table_title": "x",
                "doc_id": "d", "row_count": 1, "truncated": True,
                "rows": [{"序号": 1, "a": 1.0}], "executed_sql": "SELECT a FROM t LIMIT 2"}

    ports.register_agent_search(table_sql=fake_port)
    result = _tool().handler(table_id="t1", sql="SELECT a FROM t")
    assert result["truncated"] is True and "截断" in result["note"]


def test_mount_flag_gates_tool():
    import os

    import angineer_core.agent_configs as ac

    assert ac._table_sql_enabled.__doc__  # 开关存在
    os.environ["ANGINEER_TABLE_SQL"] = "1"
    try:
        assert ac._table_sql_enabled() is True
    finally:
        os.environ.pop("ANGINEER_TABLE_SQL", None)
    assert ac._table_sql_enabled() is False
