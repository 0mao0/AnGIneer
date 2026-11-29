"""inbox 源文件副本生命周期清理（2026-11-29 需求·二）。

覆盖：最后引用删除、其他节点引用保留、硬链接引用保留、非 inbox 路径不动、
引用信息不可读不删、删文档/删库两端集成。
"""
import os
import sqlite3
import sys
import unittest
from pathlib import Path

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../src")))

from docs_core.inbox_cleanup import cleanup_inbox_sources, inbox_root  # noqa: E402


class _FakeMeta:
    """最小 meta_store：只有 nodes.file_path 一列。"""

    def __init__(self, rows):
        self._rows = list(rows)
        self.fail = False

    def connect(self):
        if self.fail:
            raise sqlite3.OperationalError("meta 不可用")
        conn = sqlite3.connect(":memory:")
        conn.execute("CREATE TABLE nodes (file_path TEXT)")
        conn.executemany("INSERT INTO nodes VALUES (?)", [(r,) for r in self._rows])
        return conn


def _make_inbox_file(tmp_path: Path, name: str) -> Path:
    inbox = inbox_root()
    inbox.mkdir(parents=True, exist_ok=True)
    target = inbox / name
    target.write_bytes(b"pdf-bytes")
    return target


class CleanupInboxSourcesTests(unittest.TestCase):
    @pytest.fixture(autouse=True)
    def _env(self, tmp_path, monkeypatch):
        # conftest 已设 ANGINEER_DATA_ROOT=tmp_path/data；这里显式锁同名口径
        monkeypatch.setenv("ANGINEER_DATA_ROOT", str(tmp_path / "data"))
        monkeypatch.delenv("KNOWLEDGE_BASE_DIR", raising=False)
        self.tmp_path = tmp_path

    def test_last_reference_deleted(self):
        target = _make_inbox_file(self.tmp_path, "abcd1234-a.pdf")
        rel = "knowledge/inbox/abcd1234-a.pdf"
        deleted = cleanup_inbox_sources([rel], meta_store=_FakeMeta([]))
        assert deleted == [str(target.resolve())]
        assert not target.exists()

    def test_other_node_reference_kept(self):
        target = _make_inbox_file(self.tmp_path, "abcd1234-a.pdf")
        deleted = cleanup_inbox_sources(
            ["knowledge/inbox/abcd1234-a.pdf"],
            meta_store=_FakeMeta(["knowledge/inbox/abcd1234-a.pdf"]),
        )
        assert deleted == []
        assert target.exists()

    def test_absolute_and_relative_refs_match(self):
        target = _make_inbox_file(self.tmp_path, "abcd1234-a.pdf")
        deleted = cleanup_inbox_sources(
            ["knowledge/inbox/abcd1234-a.pdf"],
            meta_store=_FakeMeta([str(target.resolve())]),
        )
        assert deleted == []
        assert target.exists()

    def test_hardlink_reference_kept(self):
        target = _make_inbox_file(self.tmp_path, "abcd1234-a.pdf")
        alias = self.tmp_path / "alias.pdf"
        try:
            os.link(target, alias)
        except (OSError, NotImplementedError):
            pytest.skip("文件系统不支持硬链接")
        deleted = cleanup_inbox_sources(["knowledge/inbox/abcd1234-a.pdf"], meta_store=_FakeMeta([]))
        assert deleted == []
        assert target.exists()
        assert alias.exists()

    def test_non_inbox_path_untouched(self):
        other = self.tmp_path / "data" / "knowledge" / "libraries" / "lib" / "documents" / "d" / "source"
        other.mkdir(parents=True, exist_ok=True)
        f = other / "x.pdf"
        f.write_bytes(b"x")
        rel = "knowledge/libraries/lib/documents/d/source/x.pdf"
        deleted = cleanup_inbox_sources([rel], meta_store=_FakeMeta([]))
        assert deleted == []
        assert f.exists()

    def test_inbox_prefix_lookalike_untouched(self):
        # inbox-old/ 不能因前缀相同被当成 inbox
        lookalike = self.tmp_path / "data" / "knowledge" / "inbox-old"
        lookalike.mkdir(parents=True, exist_ok=True)
        f = lookalike / "abcd1234-a.pdf"
        f.write_bytes(b"x")
        deleted = cleanup_inbox_sources(["knowledge/inbox-old/abcd1234-a.pdf"], meta_store=_FakeMeta([]))
        assert deleted == []
        assert f.exists()

    def test_meta_unavailable_keeps_file(self):
        target = _make_inbox_file(self.tmp_path, "abcd1234-a.pdf")
        meta = _FakeMeta([])
        meta.fail = True
        deleted = cleanup_inbox_sources(["knowledge/inbox/abcd1234-a.pdf"], meta_store=meta)
        assert deleted == []
        assert target.exists()

    def test_duplicate_candidates_deduped(self):
        target = _make_inbox_file(self.tmp_path, "abcd1234-a.pdf")
        deleted = cleanup_inbox_sources(
            ["knowledge/inbox/abcd1234-a.pdf", str(target.resolve())],
            meta_store=_FakeMeta([]),
        )
        assert len(deleted) == 1


class TestDeleteNodeInbox:
    def _service(self):
        from docs_core.docs_service import get_docs_service

        return get_docs_service()

    def test_delete_node_removes_last_copy(self, tmp_path):
        ks = self._service()
        ks.create_library("lib-inbox-node", "inbox 单文档", "test")
        h = "aaaa1111"
        target = _make_inbox_file(tmp_path, f"{h}-测试文档.pdf")
        ks.register_document("lib-inbox-node", str(target), doc_id="doc-inbox-1", title="测试文档")
        assert target.exists()
        assert ks.delete_node("doc-inbox-1") is True
        assert not target.exists()

    def test_delete_node_keeps_copy_referenced_by_other_library(self, tmp_path):
        ks = self._service()
        ks.create_library("lib-inbox-a", "库A", "test")
        ks.create_library("lib-inbox-b", "库B", "test")
        h = "bbbb2222"
        target = _make_inbox_file(tmp_path, f"{h}-共享.pdf")
        ks.register_document("lib-inbox-a", str(target), doc_id="doc-share-a", title="共享")
        ks.register_document("lib-inbox-b", str(target), doc_id="doc-share-b", title="共享")
        assert ks.delete_node("doc-share-a") is True
        assert target.exists(), "另一库仍引用，副本必须保留"
        assert ks.delete_node("doc-share-b") is True
        assert not target.exists(), "最后一个引用删除后副本应回收"


class TestDeleteNodeCatalog:
    def test_delete_node_clears_doc_catalog(self, tmp_path):
        from docs_core.docs_service import get_docs_service
        from docs_core.library_registry import resolve_index_db_path
        from docs_core.step09_query.doc_search import upsert_catalog_doc

        ks = get_docs_service()
        ks.create_library("lib-catalog-del", "目录清理", "test")
        target = _make_inbox_file(tmp_path, "ffff6666-目录.pdf")
        ks.register_document("lib-catalog-del", str(target), doc_id="doc-cat-1", title="目录")
        upsert_catalog_doc(
            library_id="lib-catalog-del", doc_id="doc-cat-1", filename="目录.pdf"
        )

        def catalog_rows():
            conn = sqlite3.connect(str(resolve_index_db_path("lib-catalog-del")))
            try:
                return conn.execute(
                    "SELECT COUNT(*) FROM doc_catalog WHERE doc_id='doc-cat-1'"
                ).fetchone()[0]
            finally:
                conn.close()

        assert catalog_rows() == 1, "前置：目录行已写入"
        assert ks.delete_node("doc-cat-1") is True
        assert catalog_rows() == 0, "删文档必须清 doc_catalog，否则枚举视图出幽灵卡片"


class TestDeleteLibraryInbox:
    def _service(self):
        from docs_core.docs_service import get_docs_service

        return get_docs_service()

    def test_delete_library_removes_own_copies_only(self, tmp_path):
        ks = self._service()
        ks.create_library("lib-inbox-del", "待删库", "test")
        ks.create_library("lib-inbox-keep", "保留库", "test")
        gone = _make_inbox_file(tmp_path, "cccc3333-待删.pdf")
        keep = _make_inbox_file(tmp_path, "dddd4444-保留.pdf")
        ks.register_document("lib-inbox-del", str(gone), doc_id="doc-del-1", title="待删")
        ks.register_document("lib-inbox-keep", str(keep), doc_id="doc-keep-1", title="保留")

        assert ks.delete_library("lib-inbox-del") is True
        assert not gone.exists(), "删库应回收本库副本"
        assert keep.exists(), "其它库副本不受影响"

    def test_delete_library_keeps_copy_shared_with_other_library(self, tmp_path):
        ks = self._service()
        ks.create_library("lib-inbox-del2", "待删库2", "test")
        ks.create_library("lib-inbox-keep2", "保留库2", "test")
        shared = _make_inbox_file(tmp_path, "eeee5555-跨库.pdf")
        ks.register_document("lib-inbox-del2", str(shared), doc_id="doc-x1", title="跨库")
        ks.register_document("lib-inbox-keep2", str(shared), doc_id="doc-x2", title="跨库")

        assert ks.delete_library("lib-inbox-del2") is True
        assert shared.exists(), "还有库引用时不得删除"
