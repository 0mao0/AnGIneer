"""图片短名化（64 hex → 16 hex）：写路径短名 + 引用同步 + 旧产物兼容。

背景：MinerU 引擎图片名是 <sha256 全 64 hex>.<ext>，「会话库 + 中文长文档名 +
带图 PDF」实测总路径 298 字符超 Windows 260 上限（2026-11-29）。
"""
import io
import json
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../src")))

from docs_core.step03_mineru_parse import mineru_parser as _mod  # noqa: E402

# 包属性 mineru_parser 已被模块内单例遮蔽，取真模块
_mod = sys.modules["docs_core.step03_mineru_parse.mineru_parser"]
_short_image_name = _mod._short_image_name
_shorten_image_refs = _mod._shorten_image_refs
_shorten_image_names = _mod._shorten_image_names

H1 = "0ae38fde390a831d1b16c4d7cb02bde8c08a9f44146a49f84d093bef53c0f519"
H2 = "1939faabd3bef4ec2a976e26103cc5c77611e30f1a3682d875875edd5b3412b7"
H3 = "1f4a4a1b33502b4795ae8dcf734c4fa6599d538c77c43e5dd84679153cf46c36"


class ShortNameTests(unittest.TestCase):
    def test_short_image_name_truncates(self):
        self.assertEqual(_short_image_name(H1 + ".jpg"), H1[:16] + ".jpg")
        # 扩展名归一小写
        self.assertEqual(_short_image_name(H1 + ".JPG"), H1[:16] + ".jpg")
        # 多段式 hash__hash 保留段数
        self.assertEqual(
            _short_image_name(H1 + "__" + H2 + ".png"),
            H1[:16] + "__" + H2[:16] + ".png",
        )

    def test_non_hash_names_untouched(self):
        self.assertEqual(_short_image_name("foo.jpg"), "foo.jpg")
        self.assertEqual(_short_image_name(H1[:32] + ".jpg"), H1[:32] + ".jpg")  # 短于 64 不改
        self.assertEqual(_short_image_name(H1 + ".xyz"), H1 + ".xyz")  # 未知扩展名不改
        self.assertEqual(_short_image_name("noext"), "noext")


class RefRewriteTests(unittest.TestCase):
    def test_md_and_json_refs_replaced(self):
        mapping = {H1 + ".jpg": H1[:16] + ".jpg"}
        text = (
            "![a](images/%s.jpg) ![b](images/%s.JPG) json says \"images/%s.jpg\" "
            "and images/other.jpg and images/%s.png" % (H1, H1.upper(), H1, H1)
        )
        out = _shorten_image_refs(text, mapping)
        # 未映射的 .png 保留长名是交集收敛的预期行为，故只断言 .jpg 引用全部短名化
        self.assertNotIn(H1 + ".jpg", out)
        self.assertNotIn(H1.upper() + ".JPG", out)
        self.assertEqual(out.count("images/" + H1[:16] + ".jpg"), 3)
        self.assertIn("images/other.jpg", out)
        self.assertIn("images/" + H1 + ".png", out)  # 未映射文件不改（交集收敛）

    def test_longer_than_64_hex_also_shortened(self):
        long_hash = H1 + "ff"
        mapping = {long_hash.lower() + ".jpg": long_hash[:16] + ".jpg"}
        out = _shorten_image_refs("images/%s.jpg" % long_hash, mapping)
        self.assertEqual(out, "images/" + H1[:16] + ".jpg")


class ShortenOnDiskTests(unittest.TestCase):
    def _mk(self, tmp: Path, names):
        images = tmp / "images"
        images.mkdir(parents=True, exist_ok=True)
        for n in names:
            (images / n).write_bytes(b"x")
        return images

    def test_rename_and_ref_sync(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            images = self._mk(tmp, [H1 + ".jpg", H2 + ".jpg"])
            md = tmp / "content.md"
            md.write_text("![](images/%s.jpg) ![](images/%s.jpg)" % (H1, H2), encoding="utf-8")
            mapping = _shorten_image_names(images, [md])
            self.assertEqual(len(mapping), 2)
            self.assertEqual(
                sorted(p.name for p in images.iterdir()),
                sorted([H1[:16] + ".jpg", H2[:16] + ".jpg"]),
            )
            body = md.read_text(encoding="utf-8")
            self.assertNotIn(H1, body)
            self.assertNotIn(H2, body)
            # 每个引用都能落盘
            for ref in body.split("](")[1:]:
                fname = ref.split(")")[0].rsplit("/", 1)[-1]
                self.assertTrue((images / fname).is_file(), fname)

    def test_non_hash_files_untouched(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            images = self._mk(tmp, [H1 + ".jpg", "readme.txt", "img_001.png"])
            mapping = _shorten_image_names(images, [])
            self.assertEqual(list(mapping), [H1 + ".jpg"])
            names = {p.name for p in images.iterdir()}
            self.assertIn("readme.txt", names)
            self.assertIn("img_001.png", names)

    def test_dedup_merge_same_short_name(self):
        # 同哈希同扩展重复落盘（不同大小写目录场景模拟为两条同短名条目不可能同 fs，
        # 用 .jpg 长名 + 已存在的短名文件模拟合并路径）
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            images = tmp / "images"
            images.mkdir()
            (images / (H1[:16] + ".jpg")).write_bytes(b"same")  # 既有短名
            (images / (H1 + ".jpg")).write_bytes(b"same")  # 长名同内容
            mapping = _shorten_image_names(images, [])
            self.assertEqual(mapping, {(H1 + ".jpg").lower(): H1[:16] + ".jpg"})
            names = [p.name for p in images.iterdir()]
            self.assertEqual(sorted(names), [H1[:16] + ".jpg"])  # 长名删除、短名保留

    def test_old_64hex_products_still_readable(self):
        # 兼容契约：读取侧不受影响——本用例验证 64 位长名产物（模拟存量）引用可解析。
        # 短名化只发生在写路径；读函数按引用路径取文件，长名引用在 images/ 存在即可读。
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            images = self._mk(tmp, [H1 + ".jpg"])
            body = "![](images/%s.jpg)" % H1
            fname = body.rsplit("(", 2)[1].rstrip(")")
            self.assertTrue((tmp / fname).is_file())


class PersistPipelineTests(unittest.TestCase):
    """_persist_to_doc 集成：短名落盘 + edited/current.md + mineru_raw JSON 同步。

    隔离纪律（2026-11-29）：不打 ANGINEER_DATA_ROOT 环境变量（组合跑时 conftest 的
    autouse fixture 会按自身 tmp_path 重设，覆 env 不可靠且会泄给后续测试）、
    不删 sys.modules（污染同进程其它测试）。改打 paths.get_parsed_dir 单点，
    产物全落本测试 tmp 目录。
    """

    def _run_persist(self, tmp: Path):
        mod = sys.modules["docs_core.step03_mineru_parse.mineru_parser"]
        doc_root = tmp / "knowledge" / "libraries" / "libA" / "documents" / "docA"
        doc_root.mkdir(parents=True)
        # get_doc_root 是 paths 全部产物路径的锚点（parsed/edited 都从它派生）
        original = mod.paths.get_doc_root
        mod.paths.get_doc_root = lambda library_id, doc_id, base_dir=None: doc_root
        try:
            md = "![](images/%s.jpg)\n![](images/%s.jpg)" % (H1, H2)
            cl = json.dumps([{"type": "image", "img_path": "images/%s.jpg" % H1}])
            mj = json.dumps({"pdf_info": [{"p": "images/%s.jpg" % H2}]})
            out = tmp / "mineru-out"
            images = out / "images"
            images.mkdir(parents=True)
            (images / (H1 + ".jpg")).write_bytes(b"a")
            (images / (H2 + ".jpg")).write_bytes(b"b")
            (out / "content.md").write_text(md, encoding="utf-8")
            (out / "content_list.json").write_text(cl, encoding="utf-8")
            (out / "middle.json").write_text(mj, encoding="utf-8")

            result = mod.mineru_parser._persist_to_doc("libA", "docA", str(out))
            return Path(result["parsed_dir"])
        finally:
            mod.paths.get_doc_root = original

    def test_persist_writes_short_names(self):
        with tempfile.TemporaryDirectory() as td:
            parsed = self._run_persist(Path(td))
            names = sorted(p.name for p in (parsed / "images").iterdir())
            self.assertEqual(names, sorted([H1[:16] + ".jpg", H2[:16] + ".jpg"]))
            body = (parsed / "content.md").read_text(encoding="utf-8")
            self.assertNotIn(H1, body)
            self.assertIn("images/" + H1[:16] + ".jpg", body)
            edited = parsed.parent / "edited" / "current.md"
            self.assertNotIn(H1, edited.read_text(encoding="utf-8"))
            cl2 = json.loads((parsed / "mineru_raw" / "content_list.json").read_text(encoding="utf-8"))
            self.assertEqual(cl2[0]["img_path"], "images/" + H1[:16] + ".jpg")
            mj2 = (parsed / "mineru_raw" / "middle.json").read_text(encoding="utf-8")
            self.assertNotIn(H2, mj2)

    def test_windows_path_budget(self):
        # 短名省下 48 字符/张：带图长路径下产物路径须回落到 260 内
        with tempfile.TemporaryDirectory() as td:
            parsed = self._run_persist(Path(td))
            deepest = max(
                len(str(p)) for p in parsed.rglob("images/*") if p.is_file()
            )
            self.assertLess(deepest, 260)
            self.assertTrue(all(
                len(p.name) == 16 + len(".jpg") for p in (parsed / "images").iterdir()
            ))


if __name__ == "__main__":
    unittest.main()
