# Changelog

## 0.1.13

- fix: **inbox 源文件副本随文档/整库删除回收（无界增长修复）**——单文档入库把源文件复制到 `<数据根>/knowledge/inbox/`（DredgeAI knowledge-gateway 既有做法，节点 `file_path` 指向该副本），此前 `delete_node` 与整库删除都不清理，实测一天测试积 10 份。新增 `docs_core.inbox_cleanup`：删除收尾按「其余节点（含软删，可恢复）无同路径 `file_path`」且「文件 `st_nlink == 1`（无硬链接别名）」判定无主后回收；只动 inbox 目录内文件，引用信息读不到一律不删，异常只告警、不影响删除结果
- fix: **清理顺序契约**——`delete_node` 在节点行删除后、`delete_library` 在库目录移除后执行清理：硬链接计数只在库内 source 别名删净后才归 1，顺序反了会把共享硬链接误判为有主、副本永久泄漏。`delete_library` 的 `file_path` 快照在清 meta 行之前采集（行删后取不到）。测试 12 例（最后引用删除/跨库引用保留/硬链接保留/非 inbox 与近似前缀目录不动/引用不可读不删/删文档与删库两端集成）
- fix: **删文档同步清 `doc_catalog`（枚举视图幽灵卡片）**——目录谓词通道（`filename_contains`/`doc_type`）与标题命中只按 `doc_id` 从 catalog 取候选，行不删则已删文档仍以幽灵卡片进入枚举结果（整库删除原本已清、单文档删除漏了）。新增 `doc_search.delete_catalog_docs`，`_purge_document_artifacts` 按库分组清理；目录库缺失/无表静默 0，PG 档不写 catalog 无副作用；异常只告警、不影响删除结果

## 0.1.12

- fix: **解析产物图片文件名 64 hex → 16 hex 短名（Windows 260 路径上限修复）**——MinerU 引擎图片名是 `<sha256 全 64 hex>.<ext>`，「会话库 + 中文长文档名 + 带图 PDF」组合下实测总路径 298 字符，超 Windows 默认 260 上限，拷贝报 WinError 3、整篇解析判 failed（2026-11-29 实证）。写路径（`_persist_to_doc`）统一截前 16 hex（64 bit；单文档 ≤10⁴ 张图碰撞概率约 2.7×10⁻¹²）：images/ 目录、content.md、content_list / middle / model / layout JSON、edited/current.md 引用同批改写，产物自洽；origin.zip 归档保留引擎原名。对外 API（structure、content.md 下载、images.zip 打包）读落盘产物、自动跟随短名，无需另改
- fix: **图片去重语义保持不变**——同内容同短名合并落盘；不同内容真撞 16 位前缀（概率 ~1e-11）保留长名并告警，引用不改写、产物仍自洽。只影响写路径——历史 64 位长名产物读取不受影响（structure / content.md / images.zip / 图描述按引用路径取文件）。测试 10 例（短名/引用改写/去重/旧名兼容/落盘集成/路径预算）

## 0.1.11

- fix: **PG 档位 `/api/knowledge/stats` 500（`no such table: parse_records`）**——`compute_knowledge_stats` 的 uploads 段此前恒走 `sqlite3.connect(db_path())`，`KB_STACK=pg` 下解析记录落 PG 的 `parse_records` 表，sqlite 文件为空 → OperationalError，`/stats` 在 PG 环境永久不可用；同款修复 `step09_query/agent_port.py` `local_stats`。现两处均走 `parse_records_store.connect()`（按 `is_pg()` 分档），月份分组表达式按档位切换（`substring(...)` vs `substr(...)`），legacy 行为不变

## 0.1.10

- fix: **`/api/knowledge/stats` by_library 分组带 l.name（`GROUP BY n.library_id, l.name`）**——原 SQL 只按 `n.library_id` 分组但选取裸列 `l.name`，SQLite 放行后同 library_id 下 name 取值不确定（多库同名/缺库 LEFT JOIN 情形漂移），前端/调用方拿到不稳定的 library_name；同款缺陷修复 `step09_query/agent_port.py` 同一条聚合。纯修复，无行为契约变化

## 0.1.9

- fix(api): **v1 parse 知识树节点 title 传归一后文件名（0.1.8 复验残留）**——0.1.8 修二覆盖了 ext/台账/落盘三处，漏了 `register_document(title=...)`：encoded-word 文件名解析成功但 `nodes.title` 存的是 `=?utf-8?B?...?=` 原样串，读标/知识树显示名乱码；现传归一后值（宿主 v1 同款）。上传后 `nodes.title` 与 `parse_records.file_name`、source 文件名三处一致

## 0.1.8

> 本版吸收 DredgeAI《0.1.7 接入验收问题反馈》全部五项；一、二两项即为贵方本地 hotfix 所对应改动，0.1.8 起可移除临时补丁。

- fix(pg): **PG 档位首次解析必崩（反馈·一，阻断）**——`PgConnection.execute()` 此前漏调 `_maybe_add_returning()`，serial 主键表（`parse_records`/`parse_task_steps`/`parse_stage_steps`/`doc_blocks` 四表）INSERT 不补 `RETURNING`，`last_insert_rowid()` 恒返回 `(None,)`，解析面台账插入 `int(None)` TypeError 500；现 execute 对 `_AUTOINCREMENT_TABLES` 全表接线（回归测试 2 例，已验证无修复必红）
- fix(api): **中文文件名落盘失败（反馈·二，阻断）**——.NET 客户端按 RFC 2047 把非 ASCII 文件名编码为 encoded-word（`=?utf-8?B?...?=`），python-multipart 0.0.33 不解码，Windows 文件名禁 `?` → `open()` OSError [Errno 22]；新增 `docs_api._filename.normalize_upload_filename`：逐个 encoded-word 独立解码（明文段原样保留，多段交错安全）+ Windows 非法字符/保留设备名/路径分隔清洗，服务端不依赖客户端处理（中文原名保留）；包内与宿主 v1 同款接入。单测 7 例
- fix(api): **v1 DELETE 对齐网页端完整删除语义（反馈·三）**——此前只软删台账行，知识树节点与派生层（canonical/chunks/FTS/向量/图谱/文件）原样留存，DELETE 后检索仍命中已删文档；现走 `ks.delete_node()` 级联清理（含取消在跑任务），台账行软删留痕，幂等 404 契约不变。真 PG 档实证：删后检索 0 命中、canonical_chunks/FTS/vector_records/parse_tasks/doc_blocks 全清零
- fix(mineru): **`verify=False` 硬编码改 env 可配（反馈·四）**——新增 `MINERU_VERIFY_SSL`（三处 HTTP 调用），**默认 `true`（校验上游证书，安全默认收紧）**；自签网关经 `REQUESTS_CA_BUNDLE`/`CURL_CA_BUNDLE` 信任，遗留明文 IP 自签部署设 `MINERU_VERIFY_SSL=0` 回退旧行为
- fix(popo): **`is_available()` 认 `POPO_DOC_API_URL`（反馈·五）**——文档级 HTTP API 通道已设置即视为可用，纯 HTTP 部署（无 popo 源码树）popo 阶段不再被「依赖缺失」skipped；子进程链回退模式判定不变

## 0.1.7

- feat: **解析面进包 `docs_core.docs_api`（`[api]` extra）**——宿主 docs-api 的 v1 解析面（上传/断点续跑/状态轮询/产物下载）收进包，与检索面 `docs_core.server:app` 并列的第二入口；不依赖 cwd/sys.path/`ports.json`，端口由 uvicorn 参数决定：`uvicorn docs_core.docs_api:app --port 8312`；可选入口 `python -m docs_core.docs_api` 带 `DOCS_API_SINGLE_INSTANCE_GUARD=1` 单实例守卫（默认关）。`GET /health` 契约：HTTP 200 + `{service, started_at, pid, status: ok|degraded, config_errors?}`，配置漂移或向量守卫异常时 degraded——消费方按 body 判就绪，不只看状态码。`[api]` extra 依赖全为 PyPI 已发布包并写下限：`fastapi>=0.100` / `uvicorn>=0.30` / `python-multipart>=0.0.6`；`config_validator` 等价校验内联进包（`angineer-shared` 未上 PyPI 不引入），MINERU_CONFIGS 必填、POPO/EMBEDDING/RERANKER 可选（软阶段降级链）
- feat: **静态键鉴权（`DOCS_API_STATIC_KEYS`，逗号分隔）**——`/api/v1/*` 强制 `X-API-Key` 头；命中即放行，视作未绑定库的键（不注入也不限制查询参数 `library_id`，调用方显式传库、不传落 `default`）；键未配置时行为与宿主一致（无头 401、无效键 403）；静态键 principal（`id=None`）跳过 resume 归属比对，DB 键语义不变。键管理界面/会话/用户体系不进包（宿主网页端诉求）；上传文档仍进 API 专属文件夹（静态键文件夹名 `StaticAPI（键尾4位）`）
- feat: **解析记录走 `KB_STACK` 档位适配层**——包内记录层全部经 `docs_core.parse_records_store`（其 `connect()` 按 `is_pg()` 分流）；store 新增 `list_by_doc_id` / `list_records` / `soft_delete_record`，`insert_record` 支持 `api_key_id`。启动自愈（任务级+行级兜底，重启遗留 queued/processing 标 failed 可 resume）与图谱一库一文件拆分随包；启动向量守卫随包（embedding 维度探针，非阻塞）
- feat: **R4 两点确认结论（PG 档位落盘行为，消费方对接依据）**——① FTS：pg 档位**不是 FTS5 降级**，`sqlite_index.py` 本体无 pg 分支但 FTS 重建经 `docs_service` 装配路由到 `PgCanonicalSQLiteStore`：写入侧 bigram 展开 + `canonical_chunk_fts.fts` tsvector 生成列（GIN），查询 `to_tsquery('simple')`，bm25 升序语义以 `-ts_rank` 对齐（0.1.6 已随 pg 档上线）；legacy 档位仍是 FTS5。② 首连建库 DDL：`pg_support.iter_pg_ddl` 覆盖 `parse_records` / `parse_task_steps` / `parse_stage_steps`（含索引）与 `doc_blocks` 等全部派生表，`_AUTOINCREMENT_TABLES` 四表齐（serial 主键自动 RETURNING 支撑 `last_insert_rowid`），任务记录表随首连自动建，无需手工迁移
- chore: 宿主 `services/docs-api`（主仓库目录宿主）不受影响——旧宿主继续 sys.path 方式运行网页端全功能，其空壳 `pyproject.toml`（0.2.7，`py-modules=[]`）已标注 deprecated 指向 `docs_core[api]`

## 0.1.6

- feat: **`KB_STACK=pg` 档位（PostgreSQL + pgvector 存储后端）**——`pg_support` 把 sqlite3 连接协议翻译成 PG 方言（占位符 / `INSERT OR REPLACE`→`ON CONFLICT` / `LIKE`→`ILIKE` / `PRAGMA table_info`→information_schema / `AUTOINCREMENT`→`BIGSERIAL`），`KB_STACK=legacy|pg` 一个键原子切换、禁半迁移；新增 `PgVectorStore`（`collection_name` 复刻组隔离、`score=1-<=>`）；meta/index/canonical PG 子类，FTS 对等走 bigram 写入侧展开 + tsvector 生成列（bm25 升序语义以 `-ts_rank` 保持）；registry / parse_records / 壳 `/health` 按档位分支
- feat: **知识库并入业务库同 database，独立 schema `dredge_knowledge`**——所有连接注入 `-c search_path=dredge_knowledge,public`，核心代码裸表名零改写（`KNOWLEDGE_PG_SCHEMA` 可覆盖）；建库时 `CREATE SCHEMA IF NOT EXISTS` + 扩展显式装 `public`；information_schema 的主键/列清单查询加 `current_schemas(false)` 过滤，同库并存业务表不误命中
- feat: **中性语料包 v2（`format=neutral-v2`）**——canonical 模型形状 jsonl.gz + doc_blocks/segments 行级 + vectors parquet + sha256/计数 manifest；导出/导入走存储抽象，legacy/pg 双源双目标；导入支持 stages 断点续跑、`allow_existing`、index 段每 2000 行分批提交（48 万行单事务在远程实例断连即全盘失败），收尾自动 ANALYZE（无统计时检索 1.5s→16s）
- feat: 系统不再自动创建 default 库（空注册表保持空清单），default 删除保护放开——任何注册库都可删；PG 档位删库清理补全（canonical / 块表 / parse_records / meta 全清，此前只清向量 / 文件 / 注册表）
- fix(pg): 导入链路四连修——长 chunk 触发 PG btree 单行 2704 字节上限（改 `substring(text_clean for 500)` 前缀函数索引）；短连接在远程实例第 3328 个点撞超时（thread-local 长连接 + ping 重建 + 连接重试 3 次）；小盘实例并行查询/建索引动态共享内存 DiskFull（会话禁并行）；HNSW 索引删除判据不再依赖 DDL rowcount（恒 -1 致删而不建）
- fix(registry): 自定义库组查表按 search_path——`information_schema` 写死 `table_schema='public'` 致建组回读恒判「表不存在」（`create_group` 断言必挂、`list_custom_groups` 恒空、往自定义组建库被判未知组）
- fix: 读穿与导出两修——`get_node` 改读穿 meta（导入后不重启壳，回源/引用不再 404）；中性包导出向量按库直筛 `iter_records(library_id=...)`，不再整 collection 扫描后过滤

## 0.1.5

- feat: 图谱存储按库拆分（一库一文件）——全局 `graph.sqlite` 改为每库 `knowledge/libraries/<库>/graph.sqlite`，启动首跑自动拆分迁移（备份改名、逐表对账、幂等可重跑；失败不阻塞启动、读写回退全局文件）；图谱页签与 API、维护任务、导出产物查找全部改按库解析；拆并适配跨文件迁移
- feat: 导入闭包实体闸移除——带图谱语料包跨环境导入不再被目标实例同名词实体阻断，图谱阶段整文件按库落位（冲突闸只查库/组/文档/索引文件碰撞）
- fix(export) 三修（生产实跑实踩）：无 graph 文件的库导出整包 failed（`closing(...).close()` 在 Py3.11 无此方法）；组路由下本库图谱静默清零（导出自查改走全站唯一解析器 `resolve_graph_db_for_library`）；库根 graph/index sqlite 及 WAL/SHM 边车不再随 files/ 扫描进包（流式拷贝中途边车被 checkpoint 回收即断流）
- fix(graph): `get_graph_snapshot` 不带 doc_id 必 500——else 分支历史裸名 `store` 改 `self.store`，补回归测试钉住两形态
- chore: PoPo 解耦收官——删除内化副本，改依赖 popo-client（dgx-spark-popo 独立库）文档级 HTTP API；popo-client 依赖撤 git 直引、降为 `[popo]` extra（PEP 508 git 直引下构建容器无 git 即必败）
- fix(并发): 向量入库加并发闸（`VECTORS_MAX_CONCURRENCY` 默认 8，按到达序排队）；图谱存储 sqlite busy 超时 5s→30s——修补跑并发下 `database is locked` 失败风暴
- feat(import): 语料包 v2 导入链（上传/预检/应用/进度路由 + CLI + dry-run 预览）；retired 同 id 允许重新导入；导入补 parse_records 上传台账、library_id 正则与图谱逐表对账；支持库根级文件
- fix(retrieval): 引用解析表默认覆盖全部 cite 标记（修第 6 条以后前端回退 doc_id）；doc_search 时间维度（sort_by/date_after/date_before）与 entity_contains、doc_read section 章节读（与检索壳六端口同步）；多行表头压成单行、数据行带序号
- fix(ops): 删库 Windows 文件锁重试与 deleting 重试兜底、清 parse_records 台账；拆并拒绝同组异构桶、非空库跨桶改组拒绝、独立桶 retired 引用保护；零向量包不查 qdrant collection；PyMuPDF 钉 1.28.2 并切腾讯云 pip 镜像


## 0.1.4

- feat: **engine 端口 HTTP 面**（`docs_core.server.engine_ports`）——新增 5 个内部端点：`/internal/normalize-query`（条款号归一化）、`/internal/rerank`（phrase rerank）、`/internal/relevant-citations`（引用挑选）、`/internal/table-blocks`（canonical 表格块批量取数）、`/internal/engtool-run`（外部工具执行，404=工具不存在 / 503=注册表不可用 / 500=执行异常 三态）；复用 agent_port / reranker 同一份实现，供 chat 壳 `http_ports` 适配器消费（citations 修单）；主仓库 docs-api 同批挂载保持两端面镜像
- chore: `docs_core.server` 惰性导出（docs-api 导入 engine_ports 不再构造壳应用）；壳启动即配 `logging.basicConfig`（同 docs-api/aichat-api）

## 0.1.3

- feat: **独立宿主壳 `[server]` extra（retrieval-api）**——`docs_core.server:app` 提供只读检索面：`POST /api/knowledge/internal/retrieve`、`/internal/entity-search`、`GET /internal/doc-nodes`、`/libraries`、`/stats`、`GET /documents/{doc_id}/download`（`?disposition=inline`）、`GET /health`（含数据根 / 注册表挂载状态）。数据面全参数化（`ANGINEER_DATA_ROOT` / `KNOWLEDGE_BASE_DIR` / `QDRANT_URL` / `EMBEDDING_CONFIGS`…），不依赖仓库树；可选 `ANGINEER_API_TOKEN` 门；fastapi / uvicorn 只进 extra
- feat: **语料包（corpus package）**——新增 `docs_core.corpus_package`：按库打包（registry 行 + meta 摘行 + 组 sqlite checkpoint + documents 树 + qdrant snapshot + sha256 manifest），`iter_package_zip` 流式产出供服务端不落盘，`ExportTasks` 任务态封装（管理后台与导入侧配套在主仓库）
- feat: 库组定版换名——系统库组 `standards → system`（`DEFAULT_GROUP` 随之）、规范库组（原自建 `guifan`）→ `standards`；`GROUP_DEFAULTS` 的 collection / sqlite_file / qdrant 集合随名互换归属（迁移脚本在主仓库 `scripts/migrate_group_rename.py`）
- fix: `parse_records` 库路径改经 `resolve_data_root()` 解析——`ANGINEER_DATA_ROOT` 参数化，wheel 树外安装不再因找不到仓库树抛错（此前该路径直接 `resolve_repo_root()`）
- chore: 知识库统计聚合抽为 `docs_core.knowledge_stats`（主仓库 docs-api 与检索薄壳共用单一实现）；若干「已完结清理」注释勘误

## 0.1.2

- fix: 拆分产物的「组文件」桶在任务开始时从已注册侧钉定。拆到新库的执行全程目的地尚未注册，`_relabel_group_tables` 按 `to_lib` 现查 `resolve_index_db_path` 会回退到 `knowledge_index` 桶、把 UPDATE 写进陈年副本，组文件纹丝不动——对账「组文件改标 0/5」必败（2026-10-07 生产 `mig-cd0e1350f7fe` 实踩）。组桶现沿 P0-2 collection 同款纪律随 `migrate_doc` / `rollback_doc` / `_compensate` / `_verify` 显式传递，回滚分支从原源库钉定
- fix: 门禁与回滚注册表的收尾改走 `set_status_if_registered`——未注册的新库没有行可挂门禁、也无需 retire，原 `set_status` 缺行必 `KeyError`，会让「全部回滚」在门禁一步即崩
- chore: 新增 `tests/test_kb_migrator_group_bucket.py`——复刻生产形态（无 `group_db` 注入 + 目的地未注册 + 回退桶陈年副本）两例，修复前逐字复现 0/5 与 `KeyError`

## 0.1.1

- fix: **`import docs_core` 不再依赖数据根**。`kb_migration_audit` 的审计路径此前是模块级常量
  （`AUDIT_PATH = resolve_data_root() / "ops" / ...`），import 期就解析路径——独立安装（wheel）里
  若还没配 `KNOWLEDGE_BASE_DIR` / `ANGINEER_DATA_ROOT` / `ANGINEER_REPO_ROOT`，`import docs_core`
  直接抛 `RuntimeError`（发布后 PyPI 实装验收抓到）。现改为 `audit_path()` 延迟解析，只有真正读写审计时才解析。
- chore: 两处测试随之从 patch 常量改为 patch 函数；`test_kb_migrator_preview` 里"审计路径在 import 期就绑死、
  conftest 的环境隔离拦不住"那条注释作废（该坑随本版修复消失）。
- 说明：数据根仍须在**使用解析/审计前**配好，只是报错点从 import 期挪到了调用点（错误信息不变，仍会明确提示给哪个变量）。

## 0.1.0（对外发布基线）

首个对外发布版本：AnGIneer 的文档解析入库引擎从主仓库（`services/docs-core`）独立成包。
纯 Python 库，覆盖「源文件准备 → 格式转换 → MinerU 解析 → PoPo 强化 → 结构化 → 图描述 →
SQLite+FTS → 向量索引 → 知识图谱」九阶段管线，外加五路检索、text2sql 与产物导出；
不含 HTTP 服务与前端，大算力（版面解析 / 视觉强化 / 图描述 / embedding / rerank）全部走外部端点。

### 能力
- **九阶段管线**：`hard`/`soft` 两类阶段 + 依赖拓扑（`hard` 失败中止、`soft` 失败降级留痕），阶段级重跑与断点续跑（`resolve_stage_order` / `validate_stage_retry` / `compute_resume_stages`）；
- **结构构建**：Solo 是唯一构建者，PoPo 信号作为增强注入（对齐 / 合并 / 层级融合 / 续表/ 跨页表格续接）；
- **数据面**：canonical 七表 + FTS 全文索引（`documents/pages/blocks/outlines/chunks/tables/citation_targets`）、块级引用可溯源；
- **向量**：qdrant（默认）/ sqlite / chroma 三种 provider；
- **检索**：dense / sparse / clause / table / formula 五路召回 + 融合 + 重排，text2sql 保留入口；
- **知识图谱**：实体与关系抽取、证据包构建；
- **产物导出**：按册导 markdown / 图片 / 索引 / 图谱（`step10_export`）。

### 随包发布的内容
- **PoPo fork 随包**：上游 MinerU-Popo 的定制版（`post_processing/model_utils.py` 的 POPO_CONFIGS 多端点定制），
  以**顶层导入名 `popo`** 安装（上游无 `__init__.py`，按命名空间包收集）；产物目录（figures / output_cases / outputs）不入包。
  缺失时第 4 步按「软阶段」跳过，结构由 Solo 单独构建，链路不断；可用 `POPO_REPO_PATH` 指向自定义位置。
- **依赖**：`angineer-tree-core`（树表底座）、`angineer-ai-inference`（LLM 客户端）随 pip 自动带上。

### 发布前的包装改造（记入基线）
- **依赖对账**：源码里 13 个第三方顶层 import → 显式声明 9 个（补 `angineer-ai-inference` / `pydantic` / `PyMuPDF` / `numpy` / `python-dateutil`；
  `angineer-tree-core` 钉 `>=0.1.0,<0.2.0`）；`chromadb`、`PyYAML` 拆成 extras（`[chroma]` / `[text2sql]`），
  避免"旧向量后端 / text2sql 用不上也强装"。
- **路径注入**：`paths.resolve_repo_root()` 去掉「往上数第 6 层」的兜底（该近似只在仓库树里碰巧成立、装到 site-packages 必错），
  改为 `ANGINEER_REPO_ROOT` 显式指定 > 仓库标记探测 > 抛错并提示改用 `KNOWLEDGE_BASE_DIR` / `ANGINEER_DATA_ROOT`。
- **PoPo 随包的构建配置**：`tool.setuptools.packages.find` 开 `namespaces = true` 并按白名单收 `docs_core*` / `popo*`、
  排除 `popo.figures* / popo.output_cases* / popo.outputs*`（默认配置收不到无 `__init__.py` 的 popo）。
- **测试可独立运行**：`tests/conftest.py` 先按 dotenv 规则加载 `.env`（有则用），再补缺省——向量后端默认 `sqlite`、
  数据根指向临时目录、仅当不在仓库树内时给 `ANGINEER_REPO_ROOT`；跨服务用例（需要 docs-api）自动跳过；
  两处依赖环境变量的用例改为自带配置。独立环境基线：**507 passed / 17 skipped**（无外部服务、无网络）。

### 已知边界
- `DOCS_VECTORSTORE_PROVIDER` 必填（不设直接报错，防静默连空库）；
- 非 PDF 输入需要系统安装 LibreOffice（`LIBREOFFICE_BIN` 或 PATH）；
- 部分文档类型 / 表格续接效果依赖 MinerU 与 PoPo 端点质量，换端点后建议重跑一遍解析回归。
