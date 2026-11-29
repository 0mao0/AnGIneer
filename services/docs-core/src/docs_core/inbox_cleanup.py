"""inbox 源文件副本生命周期清理（2026-11-29 需求·二）。

契约：单文档入库把源文件复制到 ``<数据根>/knowledge/inbox/`` 下
（DredgeAI knowledge-gateway ``kb_document_ingest.py`` 的既有做法：``<uuid8>-<原文件名>``），
文档节点的 ``file_path`` 指向该副本。删除文档 / 删除整库后副本进入无主状态，
本模块在删除流程收尾时按引用判定回收，防止无界增长。

引用判定（任一为真即保留，宁可留文件也不误删）：
1. **路径引用**：仍存在其他节点（含软删节点——可恢复，文件必须还在）的
   ``file_path`` 指向同一路径；
2. **硬链接引用**：文件 ``st_nlink > 1``——库内 source 目录硬链接或其它别名
   仍引用同一 inode，删掉 inbox 这一条只会少一个名字，语义上仍是"有人引用"。

安全边界：只删 ``knowledge/inbox/`` 目录内的普通文件；引用信息读不到时
一律不删；任何异常只告警，绝不把已生效的删除动作判失败。
"""
from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any, Iterable, List, Optional, Set

logger = logging.getLogger(__name__)

INBOX_DIR_NAME = "inbox"


def inbox_root() -> Path:
    """inbox 目录：``<数据根>/knowledge/inbox``（KNOWLEDGE_BASE_DIR 覆盖时同名兄弟目录）。"""
    from .paths import resolve_knowledge_base_dir

    return resolve_knowledge_base_dir() / INBOX_DIR_NAME


def _normalize(path: Path | str) -> str:
    """路径比较键：绝对化 + 规范化 + Windows 大小写折叠（不要求文件存在）。"""
    return os.path.normcase(os.path.abspath(os.path.normpath(str(path))))


def _candidate_paths(file_paths: Iterable[str]) -> List[Path]:
    """nodes.file_path → inbox 内绝对路径（去重，非 inbox/不存在的值丢弃）。"""
    from .paths import resolve_node_file_path

    root = inbox_root()
    try:
        root_key = _normalize(root.resolve())
    except OSError:
        return []
    seen: Set[str] = set()
    result: List[Path] = []
    for raw in file_paths:
        value = str(raw or "").strip()
        if not value:
            continue
        resolved = resolve_node_file_path(value)
        if resolved is None:
            continue
        try:
            target = resolved.resolve()
        except OSError:
            continue
        key = _normalize(target)
        if key in seen:
            continue
        # 必须落在 inbox 内（前缀判定带分隔符，防 inbox-old/ 之类同名前缀误判）
        if not (key == root_key or key.startswith(root_key + os.sep)):
            continue
        seen.add(key)
        result.append(target)
    return result


def _remaining_node_paths(meta_store: Any) -> Optional[Set[str]]:
    """全部节点 file_path 的规范化集合；读不到返回 None（调用方据此放弃清理）。"""
    if meta_store is None:
        return None
    try:
        conn = meta_store.connect()
        try:
            rows = conn.execute(
                "SELECT file_path FROM nodes WHERE file_path IS NOT NULL AND file_path != ''"
            ).fetchall()
        finally:
            conn.close()
    except Exception:  # noqa: BLE001 — 引用信息不可判，宁可不删
        logger.warning("inbox 清理：读取节点 file_path 失败，跳过本轮清理", exc_info=True)
        return None

    from .paths import resolve_node_file_path

    refs: Set[str] = set()
    for row in rows or []:
        value = str(row[0] or "").strip() if row else ""
        if not value:
            continue
        resolved = resolve_node_file_path(value)
        if resolved is not None:
            refs.add(_normalize(resolved))
    return refs


def cleanup_inbox_sources(
    file_paths: Iterable[str], *, meta_store: Any = None
) -> List[str]:
    """回收无主的 inbox 源文件副本；返回实际删除的路径。

    调用时机必须在「节点行已删、文档/库目录已移除」之后，硬链接计数才能反映
    真实剩余引用。失败一律静默（仅告警）。
    """
    refs = _remaining_node_paths(meta_store)
    if refs is None:
        return []

    deleted: List[str] = []
    for candidate in _candidate_paths(file_paths):
        key = _normalize(candidate)
        if key in refs:
            continue  # 仍有节点指向它
        try:
            stat = candidate.stat()
        except OSError:
            continue  # 已不存在
        if stat.st_nlink > 1:
            continue  # 其它硬链接仍引用同一内容
        try:
            candidate.unlink()
            deleted.append(str(candidate))
        except OSError:
            logger.warning("inbox 副本删除失败: %s", candidate, exc_info=True)
    if deleted:
        logger.info("inbox 源文件副本已回收 %d 份: %s", len(deleted), deleted[:5])
    return deleted
