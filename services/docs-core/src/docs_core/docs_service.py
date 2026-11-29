"""知识库服务与仓储门面"""
from datetime import datetime
import logging
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from pydantic import BaseModel

from tree_core import tree_store

from docs_core.models.types import (
    CanonicalBlock,
    CanonicalChunk,
    CanonicalDocument,
    CanonicalPage,
    CanonicalTable,
    CitationTarget,
    SCHEMA_VERSION,
    STRUCTURED_DOC_GRAPH_STRATEGY,
)
from docs_core.step09_query.protocols.contracts import KnowledgeNode
from docs_core.step05_sqlite_fts.store.canonical_sql_store import CanonicalSQLiteStore
from docs_core.step05_sqlite_fts.store.blocks_sql_store import (
    KnowledgeIndexStore,
    KnowledgeMetaStore,
    parse_datetime,
)
from docs_core.paths import (
    resolve_knowledge_index_db_path,
    resolve_knowledge_meta_db_path,
    to_data_relative,
)
from docs_core import library_registry
from docs_core.kb_migrator import assert_library_not_migrating
from docs_core.step06_vectors import (
    ChromaVectorStore,
    QdrantVectorStore,
    SQLiteVectorStore,
    VectorRecord,
    VectorSearchHit,
    get_vectorstore_provider_name,
)

logger = logging.getLogger(__name__)


REFERENCE_TARGET_TYPE_MAP = {
    "text": "content",
    "title": "content",
    "heading": "content",
    "paragraph": "content",
    "list": "content",
    "content": "content",
    "table": "table",
    "formula": "formula",
    "equation": "formula",
    "image": "figure",
    "figure": "figure",
}


def _normalize_reference_text(value: str) -> str:
    return (
        str(value or "")
        .replace("（", "(")
        .replace("）", ")")
        .replace("－", "-")
        .replace("_", " ")
        .strip()
        .lower()
    )


def _resolve_reference_target_type(block_type: str) -> str:
    return REFERENCE_TARGET_TYPE_MAP.get(str(block_type or "").strip().lower(), "content")


def _extract_reference_identifier(value: str) -> str:
    normalized = " ".join(str(value or "").split()).strip()
    if not normalized:
        return ""
    patterns = [
        r"(表\s*\d+(?:[.\-]\d+)*)",
        r"(图\s*\d+(?:[.\-]\d+)*)",
        r"(公式\s*\d+(?:[.\-]\d+)*)",
        r"(式\s*\d+(?:[.\-]\d+)*)",
        r"(第\s*\d+(?:\.\d+)*(?:章|节|条|款|项))",
        r"^(\d+(?:\.\d+)*(?:\.\d+)*)",
    ]
    for pattern in patterns:
        matched = re.search(pattern, normalized, flags=re.IGNORECASE)
        if matched:
            return matched.group(1).replace(" ", "")
    return ""


def _build_reference_label(section_path: str, content: str, target_type: str) -> str:
    section_identifier = _extract_reference_identifier(section_path)
    if section_identifier:
        return section_identifier
    content_identifier = _extract_reference_identifier(content)
    if content_identifier:
        return content_identifier
    normalized_section = str(section_path or "").strip()
    if normalized_section:
        segments = [segment.strip() for segment in normalized_section.replace(">", "/").split("/") if segment.strip()]
        if segments:
            return segments[-1][:24]
    fallback_map = {
        "table": "表格条文",
        "formula": "公式条文",
        "figure": "图片条文",
        "content": "正文条文",
    }
    return fallback_map.get(target_type, "知识条文")


def _score_reference_candidate(
    query: str,
    section_path: str,
    content: str,
    *,
    target_type: str,
    current_doc_boost: bool,
) -> float:
    normalized_query = _normalize_reference_text(query)
    normalized_section = _normalize_reference_text(section_path)
    normalized_content = _normalize_reference_text(content)
    score = 0.0
    if not normalized_query:
        return score
    if normalized_query == normalized_section:
        score += 24.0
    elif normalized_query and normalized_query in normalized_section:
        score += 18.0
    if normalized_query and normalized_query in normalized_content:
        score += 14.0
    query_tokens = [token for token in normalized_query.replace("/", " ").split() if len(token) >= 2]
    for token in query_tokens:
        if token in normalized_section:
            score += 4.0
        if token in normalized_content:
            score += 2.5
    if target_type in {"table", "formula", "figure"}:
        score += 1.5
    if current_doc_boost:
        score += 2.0
    return score


def _build_document_candidates(
    library_id: str,
    nodes: List[Any],
    query: str,
    current_doc_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """文档级 @ 候选：标题包含即命中（前缀优先），空查询按库内顺序返回全部文档。"""
    normalized = str(query or "").strip().lower()
    items: List[Dict[str, Any]] = []
    for node in nodes:
        title = str(node.title or "").strip()
        if not title:
            continue
        if normalized:
            lowered = title.lower()
            if lowered.startswith(normalized):
                score = 2.0
            elif normalized in lowered:
                score = 1.0
            else:
                continue
        else:
            score = 1.0
        if current_doc_id and current_doc_id == node.id:
            score += 0.5
        # chip 展示去扩展名（与前端 formatCitationDocTitle 的口径一致）
        bare_title = re.sub(r"\.(pdf|docx?|xlsx?|pptx?|md|markdown|txt)$", "", title, flags=re.IGNORECASE)
        label = bare_title if bare_title.startswith("《") else f"《{bare_title}》"
        items.append({
            "target_id": node.id,
            "target_type": "document",
            "library_id": library_id,
            "doc_id": node.id,
            "doc_title": title,
            "page_idx": 0,
            "page_label": None,
            "section_path": "",
            "label": label,
            "snippet": "",
            "content": "",
            "content_type": "document",
            "score": round(score, 3),
            "rich_media": {},
            "source_version": SCHEMA_VERSION,
        })
    return items


def _dedupe_reference_candidates(
    candidates: List[Dict[str, Any]],
    limit: int,
) -> List[Dict[str, Any]]:
    """引用候选统一排序 + 去重 + 截断。"""
    candidates.sort(
        key=lambda item: (
            -float(item.get("score", 0.0) or 0.0),
            str(item.get("doc_title") or ""),
            int(item.get("page_idx") or 0),
        )
    )
    deduped: List[Dict[str, Any]] = []
    seen = set()
    for item in candidates:
        key = (
            str(item.get("target_id") or ""),
            str(item.get("doc_id") or ""),
        )
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
        if len(deduped) >= max(1, min(limit, 20)):
            break
    return deduped


class KnowledgeLibrary(BaseModel):
    """知识库。"""

    id: str
    name: str
    description: Optional[str] = None
    created_at: datetime = datetime.now()
    updated_at: datetime = datetime.now()
    # 库组注册表字段（plan-kb-split-groups §二，已完结清理）：注册表已初始化时随列表直出；
    # 未注册/注册表缺失时为空串，前端按「未分组」展示
    group_name: str = ""
    collection: str = ""
    status: str = ""


class ParseTask(BaseModel):
    """解析任务。"""

    id: str
    library_id: str
    doc_id: str
    status: str = "queued"
    progress: int = 0
    stage: str = "queued"
    stage_message: Optional[str] = None
    error: Optional[str] = None
    schema_version: str = SCHEMA_VERSION
    created_at: datetime = datetime.now()
    updated_at: datetime = datetime.now()


class DocsService:
    """对外暴露稳定接口的知识库服务。"""

    def __init__(self) -> None:
        self.libraries: List[KnowledgeLibrary] = []
        self.nodes: List[KnowledgeNode] = []
        self.parse_tasks: List[ParseTask] = []
        self.db_path = self._resolve_db_path()
        self.index_db_path = self._resolve_index_db_path()
        # KB_STACK 档位装配（原子开关，见 pg_support 模块文档）：
        # pg=PostgreSQL+pgvector 全套；legacy=SQLite+Qdrant/sqlite/chroma（原行为）。
        if self._pg_stack_active():
            from docs_core.step05_sqlite_fts.store.pg_stores import (
                PgCanonicalSQLiteStore,
                PgKnowledgeIndexStore,
                PgKnowledgeMetaStore,
            )
            self.meta_store = PgKnowledgeMetaStore(schema_version=SCHEMA_VERSION)
            self.index_store = PgKnowledgeIndexStore(schema_version=SCHEMA_VERSION)
            self.canonical_store = PgCanonicalSQLiteStore()
            self.vector_store = self._create_vector_store()
        else:
            self.meta_store = KnowledgeMetaStore(
                db_path=self.db_path,
                schema_version=SCHEMA_VERSION,
            )
            self.index_store = KnowledgeIndexStore(
                db_path=self.index_db_path,
                schema_version=SCHEMA_VERSION,
            )
            self.canonical_store = CanonicalSQLiteStore(db_path=self.index_db_path)
            self.vector_store = self._create_vector_store()
        # 组文件 store 缓存（阶段二：path → store；默认文件走 self.canonical_store/index_store 本体）
        self._canonical_stores: Dict[str, CanonicalSQLiteStore] = {}
        self._index_stores: Dict[str, KnowledgeIndexStore] = {}
        self._load_from_db()
        # 不再自动创建「默认知识库」（2026-10-29 产品拍板：默认库是噪音，
        # 空注册表保持空清单；库一律由语料包导入产生，检索缺省由调用方显式给库）

    @staticmethod
    def _pg_stack_active() -> bool:
        from docs_core.pg_support import STACK_PG, ensure_pg_ready, kb_stack

        if kb_stack() == STACK_PG:
            ensure_pg_ready()
            return True
        return False

    # 解析元数据库路径
    def _resolve_db_path(self) -> Path:
        return resolve_knowledge_meta_db_path()

    # 解析索引数据库路径
    def _resolve_index_db_path(self) -> Path:
        return resolve_knowledge_index_db_path()

    # ---- 向量 collection 路由（库组拆分：注册表解析，未注册回退 store 默认） ----

    @staticmethod
    def _collection_for_library(library_id: Optional[str]) -> Optional[str]:
        """library_id → qdrant collection。返回 None = 未注册，走 store 实例默认（旧行为）。"""
        if not library_id:
            return None
        record = library_registry.get_library(library_id)
        return record.collection if record is not None else None

    def _collection_for_doc(self, doc_id: str) -> Optional[str]:
        node = self.get_node(doc_id)
        if node is None:
            return None
        return self._collection_for_library(node.library_id)

    # ---- sqlite 组文件路由（阶段二：library_id 经注册表解析组文件，未注册回退默认单文件） ----

    def _canonical_store_for(self, library_id: Optional[str]) -> CanonicalSQLiteStore:
        default_path = getattr(self, "index_db_path", None)
        from docs_core.pg_support import STACK_PG, kb_stack

        if kb_stack() == STACK_PG:
            # PG 档位共库：全部库路由到本体单例（表自带 library_id 列）
            return self.canonical_store
        if not library_id or default_path is None:
            return self.canonical_store
        # 未注册库回退本服务默认 store（self.index_db_path 是什么就用什么——测试隔离实例
        # 指向 tmp，绝不能经全局解析绕到真盘组文件，2026-10-03 tests/unit 实踩）
        record = library_registry.get_library(library_id)
        if record is None:
            return self.canonical_store
        path = library_registry.resolve_index_db_path(library_id)
        # 组文件缺失时 resolve 回退到全局默认单文件——「默认单文件」对本服务实例就是
        # self.index_db_path（隔离测试里指向 tmp），必须归一到本体 store
        if Path(path) == Path(default_path) or Path(path) == Path(resolve_knowledge_index_db_path()):
            return self.canonical_store
        key = str(path)
        store = self._canonical_stores.get(key)
        if store is None:
            store = CanonicalSQLiteStore(db_path=Path(path))
            self._canonical_stores[key] = store
        return store

    def _index_store_for(self, library_id: Optional[str]) -> KnowledgeIndexStore:
        default_path = getattr(self, "index_db_path", None)
        from docs_core.pg_support import STACK_PG, kb_stack

        if kb_stack() == STACK_PG:
            return self.index_store
        if not library_id or default_path is None:
            return self.index_store
        record = library_registry.get_library(library_id)
        if record is None:
            return self.index_store
        path = library_registry.resolve_index_db_path(library_id)
        if Path(path) == Path(default_path) or Path(path) == Path(resolve_knowledge_index_db_path()):
            return self.index_store
        key = str(path)
        store = self._index_stores.get(key)
        if store is None:
            store = KnowledgeIndexStore(db_path=Path(path), schema_version=SCHEMA_VERSION)
            self._index_stores[key] = store
        return store

    def _library_of_doc(self, doc_id: str) -> Optional[str]:
        """doc→library 读穿反查（meta nodes 主键命中）。"""
        return self.meta_store.get_node_library_id(doc_id)

    def get_doc_library_id(self, doc_id: str) -> Optional[str]:
        """doc→library 反查公开入口（知识树懒加载聚焦：先定位所属库，再按库载入树）。"""
        return self._library_of_doc(doc_id)

    def search_nodes_by_title(self, keyword: str, limit: int = 50) -> List[Dict[str, Any]]:
        """全库标题搜索（懒加载树的远端搜索通道：未展开库的命中在此返回，前端点击时按库拉取）。"""
        return self.meta_store.search_nodes_by_title(keyword, limit)

    def _canonical_store_for_doc(self, doc_id: str) -> CanonicalSQLiteStore:
        return self._canonical_store_for(self._library_of_doc(doc_id))

    def _index_store_for_doc(self, doc_id: str) -> KnowledgeIndexStore:
        return self._index_store_for(self._library_of_doc(doc_id))

    def _doc_ids_by_store(self, doc_ids: List[str]) -> "Dict[CanonicalSQLiteStore, List[str]]":
        """doc_ids 按所属组文件分桶（key=该组 canonical store 实例）。"""
        groups: Dict[CanonicalSQLiteStore, List[str]] = {}
        for doc_id in doc_ids:
            store = self._canonical_store_for_doc(doc_id)
            groups.setdefault(store, []).append(doc_id)
        return groups

    def _all_canonical_stores(self) -> List[CanonicalSQLiteStore]:
        """全部已知组文件的 store（chunk_id 反查/全局 FTS 的扇出面）：默认文件 + 注册表各组。"""
        stores: Dict[str, CanonicalSQLiteStore] = {str(self.index_db_path): self.canonical_store}
        for record in library_registry.list_libraries():
            key = str(library_registry.resolve_index_db_path(record.library_id))
            if key not in stores:
                stores[key] = self._canonical_store_for(record.library_id)
        return list(stores.values())

    # 按配置创建当前默认向量存储实现
    def _create_vector_store(self):
        from docs_core.pg_support import STACK_PG, kb_stack

        if kb_stack() == STACK_PG:
            from docs_core.step06_vectors.pg_vector_store import PgVectorStore
            vector_store = PgVectorStore()
            logger.info("docs_core 启用向量 provider=%s, backend=%s", "pgvector", type(vector_store).__name__)
            return vector_store
        provider_name = get_vectorstore_provider_name()
        if provider_name == "sqlite":
            vector_store = SQLiteVectorStore(db_path=self.index_db_path)
            logger.info("docs_core 启用向量 provider=%s, backend=%s", provider_name, vector_store.__class__.__name__)
            return vector_store
        if provider_name == "qdrant":
            vector_store = QdrantVectorStore()
            logger.info("docs_core 启用向量 provider=%s, backend=%s", provider_name, vector_store.__class__.__name__)
            return vector_store
        if provider_name == "chroma":
            # 配置错误/存储不可用一律 fail-fast：静默回退 sqlite 会让进程跑在空库上
            # 继续答检索题（假警报病根），宁可从不起
            vector_store = ChromaVectorStore()
            logger.info("docs_core 启用向量 provider=%s, backend=%s", provider_name, vector_store.__class__.__name__)
            return vector_store
        raise ValueError(
            f"未知向量 provider={provider_name!r}，可选 qdrant/sqlite/chroma"
        )

    # 数据库行 → 领域对象（_load_from_db 与读穿读入口共用同一份字段映射）
    @staticmethod
    def _library_from_row(row: Any) -> KnowledgeLibrary:
        return KnowledgeLibrary(
            id=row["id"],
            name=row["name"],
            description=row["description"],
            created_at=parse_datetime(row["created_at"]),
            updated_at=parse_datetime(row["updated_at"]),
        )

    @staticmethod
    def _node_from_row(row: Any) -> KnowledgeNode:
        return KnowledgeNode(
            id=row["id"],
            title=row["title"],
            type=row["type"],
            parent_id=row["parent_id"],
            visible=bool(row["visible"]),
            library_id=row["library_id"],
            file_path=row["file_path"],
            status=row["status"],
            parse_progress=int(row["parse_progress"] or 0),
            parse_stage=row["parse_stage"],
            parse_error=row["parse_error"],
            parse_task_id=row["parse_task_id"],
            strategy=row["strategy"] or STRUCTURED_DOC_GRAPH_STRATEGY,
            schema_version=row["schema_version"] or SCHEMA_VERSION,
            sort_order=int(row["sort_order"] or 0),
            deleted=bool(row.get("deleted")),
            created_at=parse_datetime(row["created_at"]),
            updated_at=parse_datetime(row["updated_at"]),
        )

    # 把数据库记录加载为内存对象缓存
    def _load_from_db(self) -> None:
        self.libraries = [
            self._library_from_row(row)
            for row in self.meta_store.list_libraries()
        ]
        self.nodes = [
            self._node_from_row(row)
            for row in self.meta_store.list_nodes()
        ]
        self.parse_tasks = [
            ParseTask(
                id=row["id"],
                library_id=row["library_id"],
                doc_id=row["doc_id"],
                status=row["status"],
                progress=int(row["progress"] or 0),
                stage=row["stage"] or "queued",
                stage_message=row["stage_message"],
                error=row["error"],
                schema_version=row["schema_version"] or SCHEMA_VERSION,
                created_at=parse_datetime(row["created_at"]),
                updated_at=parse_datetime(row["updated_at"]),
            )
            for row in self.meta_store.list_parse_tasks()
        ]

    # 拆/并库迁移后刷新三快照（设计 D5）：_load_from_db 即装载逻辑，直接复用。
    def reload_scope_cache(self) -> None:
        self._load_from_db()

    def forget_library_stores(self, library_id: str) -> None:
        """删库前丢弃该库的 store 缓存引用；Windows 下缓存对象可能仍持有 sqlite 句柄。"""
        try:
            key = str(library_registry.resolve_index_db_path(library_id))
        except Exception:  # noqa: BLE001
            return
        self._canonical_stores.pop(key, None)
        self._index_stores.pop(key, None)

    # 删除指定节点集合
    def _delete_nodes(self, node_ids: List[str]) -> None:
        self.meta_store.delete_nodes(node_ids)

    # 收集节点及其全部后代节点 ID，委托给 tree_store。
    def _collect_subtree_node_ids(self, node_id: str) -> List[str]:
        with self.meta_store.connect() as conn:
            return tree_store._collect_subtree_ids(conn, node_id)

    # 收集指定节点集合中的文档节点
    def _collect_document_nodes(self, node_ids: List[str]) -> List[KnowledgeNode]:
        node_id_set = set(node_ids)
        return [
            node
            for node in self.nodes
            if node.id in node_id_set and node.type == "document"
        ]

    # 清理文档节点关联的存储产物与索引数据
    def _purge_document_artifacts(self, document_nodes: List[KnowledgeNode]) -> None:
        if not document_nodes:
            return
        from docs_core.docs_file_io import file_storage

        doc_ids = [node.id for node in document_nodes]
        self.meta_store.delete_parse_tasks_by_doc_ids(doc_ids)
        self.parse_tasks = [task for task in self.parse_tasks if task.doc_id not in set(doc_ids)]
        for node in document_nodes:
            self.meta_store.clear_parse_stages(node.id)
            index_store = self._index_store_for(node.library_id)
            index_store.clear_document_segments(node.id)
            index_store.clear_doc_blocks(node.id)
            index_store.clear_doc_block_corrections(node.id)
            self._canonical_store_for(node.library_id).clear_document(node.id)
            self.vector_store.clear_document(
                node.id, collection=self._collection_for_library(node.library_id)
            )
            file_storage.delete_document(node.library_id, node.id)
            self._delete_document_graph_data(node.library_id, node.id)
        # 目录元数据同样按文档清：只按 doc_id 取候选的目录谓词通道会继续命中已删文档
        try:
            from docs_core.step09_query.doc_search import delete_catalog_docs

            by_library: Dict[str, List[str]] = {}
            for node in document_nodes:
                by_library.setdefault(node.library_id, []).append(node.id)
            for library_id, ids in by_library.items():
                delete_catalog_docs(library_id, ids)
        except Exception:  # noqa: BLE001 — 目录清理失败不影响文档删除
            logger.warning("删除文档时清理 doc_catalog 失败", exc_info=True)

    # 回收无主的 inbox 源文件副本（2026-11-29 需求·二）。
    # 必须在节点行删除、库内 source 目录移除之后调用：硬链接计数与路径引用
    # 都要反映「真实剩余引用」。失败只告警，不影响删除结果。
    def _cleanup_inbox_sources(self, document_nodes: List[KnowledgeNode]) -> None:
        if not document_nodes:
            return
        try:
            from docs_core.inbox_cleanup import cleanup_inbox_sources

            cleanup_inbox_sources(
                [str(getattr(node, "file_path", "") or "") for node in document_nodes],
                meta_store=self.meta_store,
            )
        except Exception:  # noqa: BLE001 — 清理失败不能把删除判失败
            logger.warning("inbox 源文件清理失败（删除已生效）", exc_info=True)

    # 清理该文档在其库图谱文件中的产物（plan-graph-per-library-split：一库一文件）。
    def _delete_document_graph_data(self, library_id: str, doc_id: str) -> None:
        try:
            from docs_core.pg_support import STACK_PG, kb_stack

            if kb_stack() == STACK_PG:
                # PG 档位：图谱暂不落库（方案 §4.4 图可后置），无文件图谱可清理
                return
            from docs_core.step07_graph.graph_files import resolve_graph_db_for_library
            from docs_core.step07_graph.graph_store import GraphStore
            graph_db = resolve_graph_db_for_library(library_id)
            if graph_db.exists():
                GraphStore(str(graph_db)).delete_document(doc_id)
        except Exception as exc:
            logger.warning("清理文档 %s 的图谱数据失败: %s", doc_id, exc)

    # 生成删除节点前的影响范围预览
    def get_delete_preview(self, node_id: str) -> Optional[Dict[str, Any]]:
        target = self.get_node(node_id)
        if not target:
            return None
        subtree_node_ids = self._collect_subtree_node_ids(node_id)
        subtree_nodes = [node for node in self.nodes if node.id in set(subtree_node_ids)]
        document_nodes = self._collect_document_nodes(subtree_node_ids)
        folder_count = sum(1 for node in subtree_nodes if node.type == "folder")
        document_titles = [node.title for node in document_nodes]
        return {
            "node_id": target.id,
            "node_title": target.title,
            "node_type": target.type,
            "total_nodes": len(subtree_nodes),
            "folder_count": folder_count,
            "document_count": len(document_nodes),
            "doc_ids": [node.id for node in document_nodes],
            "doc_titles": document_titles,
            "sample_doc_titles": document_titles[:5],
        }

    # 对兄弟节点重新排序，委托给 tree_store。
    def _normalize_sibling_orders(self, library_id: str, parent_id: Optional[str]) -> None:
        with self.meta_store.connect() as conn:
            tree_store.normalize_siblings(conn, parent_id, library_id)
        siblings = [node for node in self.nodes if node.library_id == library_id and node.parent_id == parent_id]
        siblings.sort(key=lambda node: (node.sort_order, node.created_at))
        for idx, sibling in enumerate(siblings):
            if sibling.sort_order != idx:
                sibling.sort_order = idx

    # 获取知识库列表（读穿：现查 SQLite，跨进程写入的库对运行中的读方进程立即可见——
    # aichat-api 曾因启动快照看不见新建库，导致该库题目检索恒空、全拒答）。
    # 注册表已初始化时用注册行的 组/collection/状态  enrichment（注册表读穿，无缓存）。
    def list_libraries(self) -> List[KnowledgeLibrary]:
        libraries = [self._library_from_row(row) for row in self.meta_store.list_libraries()]
        records = {record.library_id: record for record in library_registry.list_libraries()}
        for library in libraries:
            record = records.get(library.id)
            if record is not None:
                library.group_name = record.group_name
                library.collection = record.collection
                library.status = record.status
        return libraries

    # 组合法性 = 内置组 ∪ 已登记自定义组（建组走 create_group；注册表读穿，不缓存）
    @staticmethod
    def _known_group(group_name: str) -> bool:
        return (
            group_name in library_registry.GROUP_DEFAULTS
            or library_registry.get_custom_group(group_name) is not None
        )

    # 建自定义库组（界面「新建组」入口；slug/内置组冲突校验在注册表层）
    def create_group(self, group_name: str, display_name: str = "") -> library_registry.GroupRecord:
        return library_registry.create_group(group_name, display_name)

    # 创建知识库（group_name 缺省落注册表默认组；注册表写入失败降级为仅 meta 记录，
    # 存储位置解析走回退默认，行为与注册表出现前一致）
    def create_library(self, library_id: str, name: str, description: str = "", group_name: str = "") -> KnowledgeLibrary:
        if group_name and not self._known_group(group_name):
            raise ValueError(f"未知库组: {group_name}（合法组 = 内置组 + 已建自定义组）")
        library = KnowledgeLibrary(id=library_id, name=name, description=description)
        self.libraries.append(library)
        self.meta_store.upsert_library(library)
        try:
            library_registry.register_library(
                library_id,
                name=name,
                description=description or "",
                group_name=group_name or library_registry.DEFAULT_GROUP,
            )
        except Exception as exc:
            logger.warning("注册表登记失败（已回退默认存储位置）: library=%s err=%s", library_id, exc)
        return library

    # 获取知识库（读穿）
    def get_library(self, library_id: str) -> Optional[KnowledgeLibrary]:
        for library in self.list_libraries():
            if library.id == library_id:
                return library
        return None

    # 更新知识库名称/描述/所属组。改组只动注册行（collection 随组默认换），不搬数据——
    # 数据物理搬迁属阶段二 flip（plan-kb-split-groups，已完结清理）；未注册库改组时补登记注册行。
    def update_library(
        self,
        library_id: str,
        name: Optional[str] = None,
        description: Optional[str] = None,
        group_name: Optional[str] = None,
    ) -> Optional[KnowledgeLibrary]:
        if group_name is not None and not self._known_group(group_name):
            raise ValueError(f"未知库组: {group_name}（合法组 = 内置组 + 已建自定义组）")
        library = self.get_library(library_id)
        if library is None:
            return None
        if group_name is not None and group_name != library.group_name:
            old_rec = library_registry.get_library(library_id)
            defaults = library_registry.group_storage_defaults(group_name)
            if old_rec is not None and defaults:
                with self.meta_store.connect() as conn:
                    nonempty = conn.execute(
                        "SELECT 1 FROM nodes WHERE library_id=? AND type='document' "
                        "AND COALESCE(deleted,0)=0 LIMIT 1",
                        (library_id,),
                    ).fetchone()
                new_bucket = (defaults.get("sqlite_file"), defaults.get("collection"))
                old_bucket = (old_rec.sqlite_file, old_rec.collection)
                if nonempty and old_bucket != new_bucket:
                    raise ValueError(
                        "非空库不能跨桶改组（旧桶 "
                        f"{old_bucket[0]}/{old_bucket[1]} → 新桶 "
                        f"{new_bucket[0]}/{new_bucket[1]}）；"
                        "请先迁移数据或保持同桶"
                    )
        if name is not None:
            library.name = name
        if description is not None:
            library.description = description
        library.updated_at = datetime.now()
        self.meta_store.upsert_library(library)
        if group_name is not None:
            try:
                library_registry.set_group(library_id, group_name)
            except KeyError:
                # 存量库可能从未进过注册表（注册表晚于 meta），补登记即完成改组
                library_registry.register_library(
                    library_id,
                    name=library.name,
                    description=library.description or "",
                    group_name=group_name,
                )
            except Exception as exc:
                logger.warning("注册表改组失败: library=%s group=%s err=%s", library_id, group_name, exc)
        return self.get_library(library_id)

    # 按组聚合库清单（多库管理 tab 数据源）：组 → 该组库列表（含文档数）。
    # 未注册库归默认组（与前端 libraryGroupOf 口径一致）；文档数以 nodes 表为准（deleted=0）。
    def list_grouped_libraries(self) -> List[Dict[str, Any]]:
        doc_counts: Dict[str, int] = {}
        try:
            with self.meta_store.connect() as conn:
                for row in conn.execute(
                    "SELECT library_id, COUNT(*) FROM nodes WHERE deleted=0 GROUP BY library_id"
                ):
                    doc_counts[row[0]] = row[1]
        except Exception as exc:
            logger.warning("分组统计文档数失败: %s", exc)
        by_group: Dict[str, List[Dict[str, Any]]] = {}
        for library in self.list_libraries():
            group = library.group_name or library_registry.DEFAULT_GROUP
            by_group.setdefault(group, []).append(
                {
                    "id": library.id,
                    "name": library.name,
                    "description": library.description,
                    "collection": library.collection,
                    "status": library.status,
                    "doc_count": doc_counts.get(library.id, 0),
                }
            )
        # 自定义组全量并入（含尚未挂库的空组，前端组下拉靠它列全）+ display_name
        display_names = {g.group_name: g.display_name for g in library_registry.list_custom_groups()}
        for group in display_names:
            by_group.setdefault(group, [])
        return [
            {
                "group_name": group,
                "is_default_group": group == library_registry.DEFAULT_GROUP,
                "known_group": group in library_registry.GROUP_DEFAULTS or group in display_names,
                "display_name": display_names.get(group, ""),
                "libraries": sorted(items, key=lambda item: item["id"]),
            }
            for group, items in sorted(by_group.items())
        ]

    # 删除知识库：级联清理该库全部节点、文档产物、图谱数据与库记录。default 禁止删除。
    def delete_library(self, library_id: str) -> bool:
        from docs_core.library_delete import delete_library_data

        try:
            delete_library_data(self, library_id)
        except Exception:  # noqa: BLE001 — 保持旧入口的 bool 契约；详情由调用方日志查看
            logger.exception("删除知识库失败: %s", library_id)
            return False
        return True

    # 获取知识库节点列表（读穿：现查 SQLite——新建库/新导文档对运行中的读方进程立即可见；
    # self.nodes 内存列表只服务本进程写入方内部的树操作，不再是读路径的真相源）
    def list_nodes(self, library_id: Optional[str] = None, visible: bool = False) -> List[KnowledgeNode]:
        nodes = [
            self._node_from_row(row)
            for row in self.meta_store.list_nodes(library_id=library_id)
            if not row["deleted"]
        ]
        if visible:
            nodes = [node for node in nodes if node.visible]
        return sorted(nodes, key=lambda node: (node.sort_order, node.created_at))

    # 创建节点，sort_order 由 tree_store 自动计算。
    def create_node(self, node: KnowledgeNode) -> KnowledgeNode:
        assert_library_not_migrating(getattr(node, "library_id", None))  # 迁移门禁（D6）
        self.nodes.append(node)
        self.meta_store.upsert_node(node)
        with self.meta_store.connect() as conn:
            tree_node = tree_store.get_node(conn, node.id)
            if tree_node:
                node.sort_order = tree_node.get("sort_order", 0)
        return node

    # 按文件路径注册文档节点
    def register_document(
        self,
        library_id: str,
        file_path: str,
        doc_id: Optional[str] = None,
        title: Optional[str] = None,
        parent_id: Optional[str] = None,
    ) -> KnowledgeNode:
        source_path = Path(file_path)
        resolved_doc_id = doc_id or source_path.stem
        existing = self.get_node(resolved_doc_id)
        if existing:
            return existing
        node = KnowledgeNode(
            id=resolved_doc_id,
            title=title or source_path.stem,
            type="document",
            parent_id=parent_id,
            library_id=library_id,
            file_path=to_data_relative(source_path),
            visible=True,
            status="pending",
        )
        return self.create_node(node)

    # 更新节点，树属性变更委托给 tree_store。
    def update_node(self, node_id: str, **kwargs: Any) -> Optional[KnowledgeNode]:
        if any(k in kwargs for k in ("parent_id", "library_id")):  # 迁移门禁（D6）：移动/换库双向都查
            current = self.get_node(node_id)
            assert_library_not_migrating(current.library_id if current else None)
            if kwargs.get("library_id"):
                assert_library_not_migrating(str(kwargs["library_id"]))
        for node in self.nodes:
            if node.id != node_id:
                continue
            old_parent_id = node.parent_id
            old_library_id = node.library_id
            for key, value in kwargs.items():
                if hasattr(node, key):
                    setattr(node, key, value)
            tree_updates: Dict[str, Any] = {}
            if "parent_id" in kwargs:
                tree_updates["parent_id"] = kwargs["parent_id"]
            if "library_id" in kwargs:
                tree_updates["scope_id"] = kwargs["library_id"]
            if "sort_order" in kwargs:
                tree_updates["sort_order"] = kwargs["sort_order"]
            if "title" in kwargs:
                tree_updates["title"] = kwargs["title"]
            if tree_updates:
                with self.meta_store.connect() as conn:
                    tree_result = tree_store.update_node(conn, node_id, tree_updates)
                    if tree_result:
                        node.parent_id = tree_result.get("parent_id")
                        node.sort_order = tree_result.get("sort_order", 0)
                        if "scope_id" in tree_updates:
                            node.library_id = tree_result.get("scope_id", node.library_id)
            parent_or_library_changed = old_parent_id != node.parent_id or old_library_id != node.library_id
            if parent_or_library_changed:
                self._normalize_sibling_orders(old_library_id, old_parent_id)
            node.updated_at = datetime.now()
            if node.type != "folder":
                self.meta_store.upsert_node(node)
            return node
        return None

    # 删除节点
    def delete_node(self, node_id: str) -> bool:
        current = self.get_node(node_id)
        assert_library_not_migrating(current.library_id if current else None)  # 迁移门禁（D6）
        if node_id not in {node.id for node in self.nodes}:
            return False
        target = self.get_node(node_id)
        to_delete = self._collect_subtree_node_ids(node_id)
        document_nodes = self._collect_document_nodes(to_delete)
        self._purge_document_artifacts(document_nodes)
        to_delete_set = set(to_delete)
        self.nodes = [node for node in self.nodes if node.id not in to_delete_set]
        self._delete_nodes(to_delete)
        self._cleanup_inbox_sources(document_nodes)
        if target:
            self._normalize_sibling_orders(target.library_id, target.parent_id)
        return True

    # 软删除节点及子树：仅标记 deleted，节点与文件系统内容保留。
    def soft_delete_node(self, node_id: str) -> bool:
        current = self.get_node(node_id)
        assert_library_not_migrating(current.library_id if current else None)  # 迁移门禁（D6）
        if node_id not in {node.id for node in self.nodes}:
            return False
        to_delete = self._collect_subtree_node_ids(node_id)
        self.meta_store.mark_nodes_deleted(to_delete, True)
        id_set = set(to_delete)
        for node in self.nodes:
            if node.id in id_set:
                node.deleted = True
        return True

    # 恢复软删除的节点及子树。
    def restore_soft_deleted_node(self, node_id: str) -> bool:
        if node_id not in {node.id for node in self.nodes}:
            return False
        to_restore = self._collect_subtree_node_ids(node_id)
        self.meta_store.mark_nodes_deleted(to_restore, False)
        id_set = set(to_restore)
        for node in self.nodes:
            if node.id in id_set:
                node.deleted = False
        return True

    # 获取节点子树内全部文档节点 ID（供 API 层级联标记解析记录等使用）。
    def get_subtree_document_ids(self, node_id: str) -> List[str]:
        if node_id not in {node.id for node in self.nodes}:
            return []
        subtree_node_ids = self._collect_subtree_node_ids(node_id)
        return [node.id for node in self._collect_document_nodes(subtree_node_ids)]

    # 获取节点
    def get_node(self, node_id: str) -> Optional[KnowledgeNode]:
        # 读穿 meta（2026-10-30）：list_nodes 已是读穿口径（真相源=meta 表），
        # get_node 仍走内存会导致「导入完成后不重启壳 → 回源/引用 404」。
        # 内存列表仅作 meta 读不到时的兜底（隔离测试/旧调用方注入场景）。
        try:
            for row in self.meta_store.list_nodes():
                if str(row["id"]) == node_id and not row["deleted"]:
                    return self._node_from_row(row)
        except Exception:  # noqa: BLE001 — meta 读失败退回内存
            logger.warning("get_node 读穿 meta 失败，退回内存: %s", node_id, exc_info=True)
        for node in self.nodes:
            if node.id == node_id:
                return node
        return None

    # 创建解析任务
    def create_parse_task(self, task_id: str, library_id: str, doc_id: str) -> ParseTask:
        assert_library_not_migrating(library_id)  # 迁移门禁（D6）：migrating 库拒绝入库/重解析
        now = datetime.now()
        task = ParseTask(
            id=task_id,
            library_id=library_id,
            doc_id=doc_id,
            status="queued",
            progress=0,
            stage="queued",
            created_at=now,
            updated_at=now,
        )
        self.parse_tasks = [task, *[item for item in self.parse_tasks if item.id != task_id]]
        self.meta_store.upsert_parse_task(task)
        return task

    # 记录解析步骤
    def log_parse_step(self, task_id: str, doc_id: str, stage: str, progress: int, stage_message: Optional[str] = None) -> None:
        self.meta_store.insert_parse_task_step(task_id, doc_id, stage, progress, stage_message)

    # 获取解析步骤历史
    def get_parse_task_steps(self, task_id: str) -> list[dict]:
        return self.meta_store.get_parse_task_steps(task_id)

    # 记录阶段内分析步骤（MinerU 产物 / PoPo 对齐 / 信号注入等）
    def log_stage_step(self, doc_id: str, stage: str, step: str, status: str = "done", detail: str = "") -> None:
        self.meta_store.insert_parse_stage_step(doc_id, stage, step, status, detail)

    # 获取文档各阶段的分析步骤明细
    def list_stage_steps(self, doc_id: str) -> list[dict]:
        return self.meta_store.list_parse_stage_steps(doc_id)

    # 获取解析任务
    def get_parse_task(self, task_id: str) -> Optional[ParseTask]:
        for task in self.parse_tasks:
            if task.id == task_id:
                return task
        return None

    # 更新解析任务
    def update_parse_task(self, task_id: str, **kwargs: Any) -> Optional[ParseTask]:
        task = self.get_parse_task(task_id)
        if not task:
            return None
        for key, value in kwargs.items():
            if hasattr(task, key):
                setattr(task, key, value)
        task.updated_at = datetime.now()
        self.meta_store.upsert_parse_task(task)
        return task

    # 请求取消解析任务
    def request_parse_task_cancel(self, task_id: str, message: str = "用户手动取消任务") -> Optional[ParseTask]:
        task = self.get_parse_task(task_id)
        if not task:
            return None
        return self.update_parse_task(
            task_id,
            status="cancel_requested",
            stage="cancel_requested",
            stage_message=message,
            error=message,
        )

    # 判断解析任务是否已请求取消
    def is_parse_task_cancel_requested(self, task_id: str) -> bool:
        task = self.get_parse_task(task_id)
        if not task:
            return False
        return str(task.status or "").strip() == "cancel_requested"

    # 删除文档结构化片段
    def clear_document_segments(self, doc_id: str, strategy: Optional[str] = None) -> int:
        return self._index_store_for_doc(doc_id).clear_document_segments(doc_id, strategy)

    # 保存文档结构化片段
    def save_document_segments(
        self,
        doc_id: str,
        library_id: str,
        strategy: str,
        items: List[Dict[str, Any]],
    ) -> int:
        return self._index_store_for(library_id).save_document_segments(doc_id, library_id, strategy, items)

    # 查询文档结构化片段
    def list_document_segments(
        self,
        doc_id: str,
        strategy: str,
        item_type: Optional[str] = None,
        keyword: Optional[str] = None,
        limit: int = 200,
    ) -> List[Dict[str, Any]]:
        return self._index_store_for_doc(doc_id).list_document_segments(
            doc_id=doc_id,
            strategy=strategy,
            item_type=item_type,
            keyword=keyword,
            limit=limit,
        )

    # 统计文档结构化片段
    def get_document_segment_stats(self, doc_id: str) -> Dict[str, Any]:
        return self._index_store_for_doc(doc_id).get_document_segment_stats(doc_id)

    # 保存整份 canonical document SQLite 真相源
    def save_canonical_document(self, document: CanonicalDocument) -> Dict[str, int]:
        stats = self._canonical_store_for(document.library_id).save_document(document)
        self.rebuild_document_indexes(document.doc_id, document)
        return stats

    # 仅保存 canonical document 不重建向量索引（FTS 由 canonical_store.save_document 内部处理）
    def save_canonical_document_bare(self, document: CanonicalDocument) -> Dict[str, int]:
        return self._canonical_store_for(document.library_id).save_document(document)

    # 仅重建 FTS 索引
    def rebuild_document_fts(self, doc_id: str) -> None:
        self._canonical_store_for_doc(doc_id).rebuild_chunk_fts(doc_id)

    # 仅重建向量索引
    def rebuild_document_vectors(
        self,
        doc_id: str,
        canonical_document: Optional[CanonicalDocument] = None,
        on_step: Optional[Callable[[str, str, str], None]] = None,
    ) -> int:
        from docs_core.step06_vectors import build_vector_records

        document = canonical_document or self._canonical_store_for_doc(doc_id).get_document(doc_id)
        if document is None:
            raise ValueError(f"canonical document 不存在: {doc_id}")
        if on_step is not None:
            on_step("canonical 读取", "done", f"{len(document.blocks)} blocks / {len(document.chunks)} chunks")
        vector_records = build_vector_records(document)
        if on_step is not None:
            on_step("向量记录构建", "done", f"{len(vector_records)} 条")
        collection = self._collection_for_library(getattr(document, "library_id", ""))
        self.vector_store.clear_document(doc_id, collection=collection)
        written = 0
        if vector_records:
            written = self.vector_store.upsert_records(vector_records, collection=collection) or 0
        # 静默失败收口（2026-09-14 生产实踩：209 chunk 文档重建后 0 个点，
        # 全部记录因空向量被 upsert 静默跳过，调用方毫无感知）：应写 ≠ 实写必须炸
        if written != len(vector_records):
            raise RuntimeError(
                f"向量写入缺口: doc_id={doc_id} 应写 {len(vector_records)} 条，"
                f"实写 {written} 条（空向量被静默跳过，检查 embedding provider）"
            )
        if on_step is not None:
            on_step("向量索引落库", "done", f"{written} 条落库")
        return written

    # 以语义图为唯一真相源重建 canonical 与向量索引
    def save_semantic_graph_projection(
        self,
        library_id: str,
        doc_id: str,
        graph_data: Dict[str, Any],
        *,
        title: str = "",
    ) -> Dict[str, int]:
        from docs_core.step06_vectors import build_vector_records
        from docs_core.step05_sqlite_fts.rebuild.graph_rebuilder import rebuild_canonical_document_from_graph

        canonical_document = rebuild_canonical_document_from_graph(
            library_id=library_id,
            doc_id=doc_id,
            graph_data=graph_data,
            title=title,
        )
        stats = self._canonical_store_for(library_id).save_document(canonical_document)
        self.rebuild_document_indexes(doc_id, canonical_document)
        return stats

    # 统一重建文档 FTS 与向量索引，支持 chunk 级增量刷新
    def rebuild_document_indexes(
        self,
        doc_id: str,
        canonical_document: CanonicalDocument,
        *,
        changed_chunk_ids: Optional[List[str]] = None,
    ) -> None:
        from docs_core.step06_vectors import build_vector_records

        self._canonical_store_for(getattr(canonical_document, "library_id", "") or None).rebuild_chunk_fts(doc_id)
        vector_records = build_vector_records(canonical_document, only_chunk_ids=changed_chunk_ids)
        collection = self._collection_for_library(getattr(canonical_document, "library_id", ""))
        normalized_chunk_ids = [item for item in (changed_chunk_ids or []) if item]
        if normalized_chunk_ids:
            self.vector_store.delete_records(doc_id=doc_id, entity_ids=normalized_chunk_ids, collection=collection)
        else:
            self.vector_store.clear_document(doc_id, collection=collection)
        written = 0
        if vector_records:
            written = self.vector_store.upsert_records(vector_records, collection=collection) or 0
        if written != len(vector_records):
            raise RuntimeError(
                f"向量写入缺口: doc_id={doc_id} 应写 {len(vector_records)} 条，"
                f"实写 {written} 条（空向量被静默跳过，检查 embedding provider）"
            )

    # 读取整份 canonical document
    def get_canonical_document(self, doc_id: str) -> Optional[CanonicalDocument]:
        return self._canonical_store_for_doc(doc_id).get_document(doc_id)

    # 清理指定文档的向量索引
    def clear_document_vectors(self, doc_id: str, entity_types: Optional[List[str]] = None) -> int:
        return self.vector_store.clear_document(
            doc_id, entity_types, collection=self._collection_for_doc(doc_id)
        )

    # 保存文档向量索引记录
    def save_document_vectors(self, records: List[VectorRecord]) -> int:
        collection = self._collection_for_library(records[0].library_id) if records else None
        return self.vector_store.upsert_records(records, collection=collection)

    # 查询向量索引命中
    def search_document_vectors(
        self,
        query_embedding: List[float],
        *,
        doc_ids: Optional[List[str]] = None,
        entity_types: Optional[List[str]] = None,
        top_k: int = 10,
        library_id: Optional[str] = None,
    ) -> List[VectorSearchHit]:
        return self.vector_store.search(
            query_embedding,
            doc_ids=doc_ids,
            entity_types=entity_types,
            top_k=top_k,
            collection=self._collection_for_library(library_id),
        )

    # 获取单文档向量索引统计
    def get_document_vector_stats(self, doc_id: str) -> Dict[str, Any]:
        return self.vector_store.get_document_stats(
            doc_id, collection=self._collection_for_doc(doc_id)
        )

    # 查询 canonical chunks
    def list_canonical_chunks(
        self,
        doc_id: str,
        chunk_types: Optional[List[str]] = None,
        keyword: Optional[str] = None,
        limit: int = 200,
    ) -> List[CanonicalChunk]:
        return self._canonical_store_for_doc(doc_id).list_chunks(
            doc_id=doc_id,
            chunk_types=chunk_types,
            keyword=keyword,
            limit=limit,
        )

    # 查询 canonical blocks
    def list_canonical_blocks(
        self,
        doc_id: str,
        block_types: Optional[List[str]] = None,
        keyword: Optional[str] = None,
        limit: int = 200,
    ) -> List[CanonicalBlock]:
        return self._canonical_store_for_doc(doc_id).list_blocks(
            doc_id=doc_id,
            block_types=block_types,
            keyword=keyword,
            limit=limit,
        )

    # 查询图级 citation targets
    def list_citation_targets(self, doc_id: str, limit: int = 200) -> List[Dict[str, Any]]:
        return self._canonical_store_for_doc(doc_id).list_citation_targets(doc_id=doc_id, limit=limit)

    # 查询单个 citation target
    def get_citation_target(self, doc_id: str, target_id: str) -> Optional[Dict[str, Any]]:
        return self._canonical_store_for_doc(doc_id).get_citation_target(doc_id=doc_id, target_id=target_id)

    # 查询 canonical tables
    def list_canonical_tables(
        self,
        doc_id: str,
        table_types: Optional[List[str]] = None,
        keyword: Optional[str] = None,
        limit: int = 100,
    ) -> List[CanonicalTable]:
        return self._canonical_store_for_doc(doc_id).list_tables(
            doc_id=doc_id,
            table_types=table_types,
            keyword=keyword,
            limit=limit,
        )

    # ---- query 层数据端口直通（QueryDataPort）----
    def list_canonical_pages(self, doc_id: str) -> List[CanonicalPage]:
        """列出 canonical pages。"""
        return self._canonical_store_for_doc(doc_id).list_pages(doc_id)

    def search_citation_targets(self, doc_id: str, query: str, limit: int = 20) -> List[Dict[str, object]]:
        """按文本检索引用目标。"""
        return self._canonical_store_for_doc(doc_id).search_citation_targets(doc_id, query, limit)

    def search_chunk_fts(
        self,
        doc_id: Optional[str],
        query: str,
        limit: int = 20,
        library_ids: Optional[List[str]] = None,
    ) -> List[Dict[str, object]]:
        """按 FTS 检索 chunk；doc_id 为 None 时按库集合路由：
        给了 library_ids 只查这些库涉及的组文件（组内截断再合并，BM25 同组可比）；
        不给时保持旧行为（全部组文件扇出，单库调用方不受影响）。"""
        if doc_id:
            return self._canonical_store_for_doc(doc_id).search_chunk_fts(doc_id, query, limit)
        if library_ids:
            stores: Dict[str, CanonicalSQLiteStore] = {}
            for lib in library_ids:
                store = self._canonical_store_for(lib)
                # 去重键优先 db_path；无 db_path 的伪 store 用对象 id 兜底防误合并
                db_path = str(getattr(store, "db_path", "") or "")
                stores.setdefault(db_path or f"obj:{id(store)}", store)
            merged: List[Dict[str, object]] = []
            for store in stores.values():
                merged.extend(store.search_chunk_fts(None, query, limit, library_ids=library_ids))
            merged.sort(key=lambda row: (float(row.get("bm25_score") or 0.0), str(row.get("chunk_id") or "")))
            return merged[: max(1, min(200, limit))]
        merged = []
        for store in self._all_canonical_stores():
            merged.extend(store.search_chunk_fts(None, query, limit))
        merged.sort(key=lambda row: (float(row.get("bm25_score") or 0.0), str(row.get("chunk_id") or "")))
        return merged[: max(1, min(200, limit))]

    def list_blocks_by_clause_refs(self, doc_id: str, clause_refs: List[str], limit: int = 12) -> List[Dict[str, object]]:
        """按条款引用精确召回块。"""
        return self._canonical_store_for_doc(doc_id).list_blocks_by_clause_refs(doc_id, clause_refs, limit)

    # ---- 批量取数直通（检索扇出合并，替代逐文档循环）----
    def list_pages_for_docs(self, doc_ids: List[str]) -> List[CanonicalPage]:
        """批量列出多文档 canonical pages（跨组文件自动分桶合并）。"""
        pages: List[CanonicalPage] = []
        for store, bucket in self._doc_ids_by_store(doc_ids).items():
            pages.extend(store.list_pages_for_docs(bucket))
        return pages

    def search_citation_targets_for_docs(
        self, doc_ids: List[str], query: str, per_doc_limit: int = 40
    ) -> List[Dict[str, object]]:
        """批量检索多文档 citation targets（逐文档上限语义不变；跨组分桶合并）。"""
        merged: List[Dict[str, object]] = []
        for store, bucket in self._doc_ids_by_store(doc_ids).items():
            merged.extend(store.search_citation_targets_for_docs(bucket, query, per_doc_limit))
        return merged

    def list_chunks_by_ids(self, chunk_ids: List[str]) -> List[CanonicalChunk]:
        """按 chunk_id 集合批量反查完整 chunk（chunk→doc 无映射，扇出全部已知组文件）。"""
        if not chunk_ids:
            return []
        merged: List[CanonicalChunk] = []
        for store in self._all_canonical_stores():
            merged.extend(store.list_chunks_by_ids(chunk_ids))
        return merged

    def list_chunks_for_docs(
        self, doc_ids: List[str], keyword: Optional[str] = None, per_doc_limit: int = 60
    ) -> List[CanonicalChunk]:
        """批量查询多文档 chunks（逐文档上限语义不变；跨组分桶合并）。"""
        merged: List[CanonicalChunk] = []
        for store, bucket in self._doc_ids_by_store(doc_ids).items():
            merged.extend(store.list_chunks_for_docs(bucket, keyword=keyword, per_doc_limit=per_doc_limit))
        return merged

    def list_blocks_for_docs(
        self,
        doc_ids: List[str],
        block_types: Optional[List[str]] = None,
        keyword: Optional[str] = None,
        per_doc_limit: int = 60,
    ) -> List[CanonicalBlock]:
        """批量查询多文档 blocks（逐文档上限语义不变；跨组分桶合并）。"""
        merged: List[CanonicalBlock] = []
        for store, bucket in self._doc_ids_by_store(doc_ids).items():
            merged.extend(
                store.list_blocks_for_docs(bucket, block_types=block_types, keyword=keyword, per_doc_limit=per_doc_limit)
            )
        return merged

    def list_blocks_in_page_range(self, doc_id: str, page_min: int, page_max: int) -> List[CanonicalBlock]:
        """按页范围取文档 blocks（公式上下文邻近页拉取）。"""
        return self._canonical_store_for_doc(doc_id).list_blocks_in_page_range(doc_id, page_min, page_max)

    # 按 block_uid 列表批量查询富媒体字段。
    def get_blocks_rich_media(self, doc_id: str, block_uids: List[str]) -> Dict[str, Dict[str, Any]]:
        return self._index_store_for_doc(doc_id).get_blocks_rich_media(doc_id=doc_id, block_uids=block_uids)

    # 搜索可供 @ 引用的知识候选。
    def search_references(
        self,
        library_id: str,
        query: str,
        *,
        limit: int = 10,
        types: Optional[List[str]] = None,
        current_doc_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        normalized_query = str(query or "").strip()
        allowed_types = {
            str(item or "").strip().lower()
            for item in (types or ["content", "table", "formula", "figure"])
            if str(item or "").strip()
        }
        keyword_candidates: List[Optional[str]] = []
        if normalized_query:
            keyword_candidates.append(normalized_query)
            fallback_tokens = [
                token for token in normalized_query.replace("/", " ").replace("-", " ").split()
                if len(token) >= 2
            ]
            keyword_candidates.extend(token for token in fallback_tokens if token not in keyword_candidates)
        else:
            keyword_candidates.append(None)

        nodes = [
            node for node in self.list_nodes(library_id)
            if node.type == "document"
        ]
        candidates: List[Dict[str, Any]] = []
        # document 类型 = 文档级 @ 提及候选（@ 最多到文档，不下探块/章节）；
        # 只请求 document 时跳过块级扫描，避免无谓的 canonical 查询。
        if "document" in allowed_types:
            candidates.extend(
                _build_document_candidates(library_id, nodes, normalized_query, current_doc_id)
            )
        block_types = allowed_types - {"document"}
        if not block_types:
            return _dedupe_reference_candidates(candidates, limit)
        for node in nodes:
            blocks = []
            for keyword in keyword_candidates:
                blocks = self.list_canonical_blocks(
                    doc_id=node.id,
                    keyword=keyword or None,
                    limit=max(limit * 6, 40),
                )
                if blocks:
                    break
            if not blocks:
                continue
            rich_media_map = self.get_blocks_rich_media(node.id, [block.block_id for block in blocks])
            page_labels = {
                page.page_idx: page.printed_page_label
                for page in self._canonical_store_for(library_id).list_pages(node.id)
                if page.printed_page_label
            }
            for block in blocks:
                target_type = _resolve_reference_target_type(block.block_type)
                if target_type not in allowed_types:
                    continue
                block_content = str(block.text or block.text_clean or "").strip()
                score = _score_reference_candidate(
                    normalized_query,
                    block.section_path,
                    block_content,
                    target_type=target_type,
                    current_doc_boost=bool(current_doc_id and current_doc_id == node.id),
                )
                if not normalized_query:
                    score = 1.0 + (2.0 if current_doc_id and current_doc_id == node.id else 0.0)
                if score <= 0:
                    continue
                rich_media = dict(rich_media_map.get(block.block_id, {}) or {})
                source_file_name = self.get_doc_source_file_name(node.id)
                if source_file_name and not rich_media.get("source_file_name"):
                    rich_media["source_file_name"] = source_file_name
                candidates.append({
                    "target_id": block.block_id,
                    "target_type": target_type,
                    "library_id": library_id,
                    "doc_id": node.id,
                    "doc_title": node.title,
                    "page_idx": int(block.page_idx or 0) + 1,
                    "page_label": page_labels.get(int(block.page_idx or 0)),
                    "section_path": block.section_path or "",
                    "label": _build_reference_label(block.section_path or "", block_content, target_type),
                    "snippet": block_content[:240],
                    "content": block_content,
                    "content_type": target_type,
                    "score": round(score, 3),
                    "rich_media": rich_media,
                    "source_version": SCHEMA_VERSION,
                })
        return _dedupe_reference_candidates(candidates, limit)

    # 获取文档节点的源文件名。
    def get_doc_source_file_name(self, doc_id: str) -> str:
        node = self.get_node(doc_id)
        if node and node.file_path:
            return str(node.file_path)
        return ""


_docs_service: Optional["DocsService"] = None


def get_docs_service() -> "DocsService":
    """获取全局知识库服务实例（懒加载单例）。"""
    global _docs_service
    if _docs_service is None:
        _docs_service = DocsService()
    return _docs_service


class _DocsServiceProxy:
    """模块级懒加载代理，使 docs_service.xxx 自动触发 get_docs_service()。"""

    def __getattr__(self, name):
        return getattr(get_docs_service(), name)

    def __bool__(self):
        return True


docs_service = _DocsServiceProxy()


__all__ = [
    "KnowledgeLibrary",
    "KnowledgeNode",
    "DocsService",
    "ParseTask",
    "SCHEMA_VERSION",
    "docs_service",
    "get_docs_service",
]
