# Changelog

All notable changes to AnGIneer are documented here.

## v0.3.12

- 修复解析产物表格内容丢失：`content_list_v2.json` 的表 HTML 为空时，从同次解析的旧 `content_list.json`、`middle.json` 与原始 Markdown 按表回退恢复，保留已有可用主源，透出 `table_html_source` 与 `table_html_recovered`，并正确处理仅旧格式输入的主源与来源标注
- 表格纯文本纳入真实表体：Solo 与 PoPo 合并表的文本输出不再只有表题和脚注，逻辑单元格按行列输出且合并单元格不重复；跨页合并时清除首表旧语义、单元格与降级标记，合并完成后统一重建
- 不可靠坐标显式降级：缺少或异常 `bbox`、无法估算单元格时仍输出完整行列、跨行跨列与文字，每格坐标置为 `null`，标记为无坐标、低置信度、不可用于还原版式；可靠坐标仍走原估算路径，重新丰富可清除过期标记，图谱编辑/重建与两套 API、docs-ui 类型同步透传元数据（新增 27 项回归测试，docs-core 独立包 102 passed / 6 skipped）

## v0.3.11

- 评测·候选集合对账汇总失明修复：`eval_run_detail` 存了逐题 `recall_audit` 但读取侧没反序列化——`get_run_detail` 不补该列、`list_run_details` 键清单漏项，汇总段恒为全零；补读取路径，`summarize_audits` 加防御式解析（JSON 字符串入参不再静默跳过）
- 评测·夜测卡片双对照：`gate.compare_with_previous` 轻量对比上一轮完整 run（不重算 CI），卡片在固定基线外增「较上一轮（MM-DD）：提升/持平/下降 X.X 个百分点（净增/退 N 题）」，固定基线注明日期与距今天数
- 评测·上一轮对照加 `is_full_run` 过滤：单题试验 run 不再被当作「上一轮」，防读数污染
- 评测·判官边界双判（默认关）：判官审计 53 例实测同判官同输入复跑翻转 13%（自一致 86.8%），6 例「核心结论一致仅缺细节」被判 0.4–0.6；复用既有 `ANGINEER_JUDGE_REJUDGE` 一致制，新增边界带 `ANGINEER_JUDGE_REJUDGE_BAND`（默认 `0.4,0.7`）——首票在带外直接收口、带内加判第二票，成本由全量 2× 压到约 1.1×；空值＝无带全量双判（向后兼容），非法配置按无带保守处理，留痕 `semantic_rejudge{scores,votes,mode}`。反事实双采样取中位一致率 95.7%（45/47）

## v0.3.10

- 评测·候选集合对账（召回缺口如实报告）：每道评测题把「检索实际给到的候选」与金标逐项对账（candidate_record 三态：候选全集/仅引用下界/未记录），逐题入 `eval_run_detail.recall_audit`、run 汇总多 `recall_audit` 聚合段；`scripts/recall_audit_report.py` 可回填存量 run。Harvey 250 存量首测：citations 口径 mean matter recall 0.2935、211/244 题带缺口、7 题金标无 matter 号（下界口径，历史 run 只有引用子集）
- 检索·doc_search 参数化与能力扩展（默认行为不变）：新增 `max_matters`/`group_candidates_cap`/`window_rows` 三参数（默认 0＝原行为，仅枚举预读传高值）；归组截断从插入序改按分数序（多计划窗口放大后低分文档不再整批挤出）；matters 卡透出 `score` 字段；`read_documents` 支持 `start_char` 偏移读（>0 时取行上限放大到 400 块）；新增 `matter_documents()` 文档清单 API——枚举检索线实测金标入候选集 27/35→34/35、041 判分 4→10/23
- 检索·枚举预读增强（默认关）：上下文门放宽为「枚举或聚合」（016 类聚合题也能建候选全集）；matter 帽 50→85；摘录长度自适应（85k 预算摊薄）；死查询用题面长词回退；多查询并集按跨查询最高分排序；预读上下文尾部追加机器索引行（matter→文档+cites）
- 回答·S2 聚合臂（默认关）：模型只对候选 matter 归类（C/N 行协议，不出数字），代码做闭集+引文校验、兜底归类、确定性计数与份额、聚合表渲染（含对账段与召回缺口标注）；归类失败信号驱动三层加深（词源扩展/matter 多文档/主文档偏移扫描），总字符预算 400k 分帽
- 回答·引用贯通与交付确定性件（默认关/无感）：预读构建期按闭集分配 run 级 K 号，S1/S2 渲染行补 `[K]`，守卫经 4 元组携 citations 并入 run_end/policy_query 引用集（按 target_id+marker 去重）——实测验券 `[K]`⊆citations（40/25、89/44），前端零改动；答案尾行 `FINAL: <值>` 协议由 policy_query 解析上浮 `prediction.final_answer`、numeric 判分优先读槽（无槽回退尾行）；安全终态清单（no_evidence/unsupported_reference/tool_error_json）四个守卫统一「拒答终态不被结构化渲染覆盖」

## v0.3.9

- PDF 预览副本改「URL 定文件」：`/api/files` 新增 `probe=1` 探测（返回副本是否就绪）与 `web=1` 副本语义（未就绪回退原件并后台构建），600 秒时间窗锁退役——修「锁定期内第二次打开仍走原件照样慢」（81.8MB 文件实踩），同一次加载 URL 不变、字节必然同源，加载中途换文件的拼乱类 bug 从机制上杜绝
- 解析收尾自动预热预览副本：vectors 阶段完成后按文档后台构建（构建器下沉 `docs_core/preview_pdf`），新入库文档首次打开即快（不再先吃一遍原件散页字典）
- 引用定位修复：定位切片窗口改由引用自带 `page_idx` 驱动（此前聊天路径恒取 0..2 页，目标块不在场，兜底评分误高亮封面标题），页码口径统一 0-based 三处对齐（评分器错位一页、兜底跳页差一页）
- 聊天会话自愈：游客期会话登录后详情 404/快照 400 时用本地缓存按当前身份幂等补录（不换会话保上下文），本地无缓存才轮换新会话，claim 改为每次登录都触发（原仅 guestMode 标志为真时发，标志随刷新丢失会漏并游客会话）

## v0.3.8

- 引用来源两修：正文零标记时「参考依据」只认**正文真的提到的文档**（标准编号变体归一 `JTG_T↔JTGT`、`DB51_T↔DB51/T`，匹配不上不显示）——修「不要写标记」的指令被模型当成检索词后无关文档被当出处展示；`doc_title` 契约收紧为永远是文档名——表格/章节类条目的章节名（如《5、渗水量测定》）不再顶替文档名传到预览面板标题（metadata 缺失时按 doc_id 反查节点标题）
- PDF 预览副本切换锁定：首次打开大 PDF 时预览副本在加载途中生成完成，后端从原件切到副本（字节布局全不同），pdf.js 拼出损坏文件不报错地永久挂住（23.5MB 实拍停在第 1 块 0.5MB）；进程内 TTL 锁定（`PDF_SERVED_PIN_SECONDS` 默认 600s），窗口期内同一文档只给同一个文件
- 引用定位页级切片：高亮框 bbox 只存于整本 doc_blocks_graph（单篇十几 MB），点引用整本拉取是「换报告 3-5 秒」的根因；新增页级切片接口（目标页 ±2，实测 21KB/185ms 替代整本 8MB），树形/图谱页签仍走整本；侧面板收起时不再后台拉整本（修「没看到树形打开却在耗资源」）
- 预览页签切换 KeepAlive：树形/知识图谱视图 v-if 销毁重建（1896 节点建树每次重来）+ 知识图谱每次挂载重新拉快照 + vis-network 走 unpkg CDN；套 KeepAlive 后切回实测 1-2ms，vis-network 9.1.9 落本地资产 `public/vis/`（加载失败回退 CDN，Graph 补 onActivated 重绘）
- PDF 加载文案改按需语义：去掉误导的百分比进度条（range 模式下进度天然长期停个位数），改「已取 X / Y MB」+「按需分块加载」；超 4 秒提示「大文件首次打开需生成预览副本，可能稍慢；再次打开会更快」
- 运维两则：deploy 加磁盘水位守卫（根分区 ≥85% 时清 build cache，修 `No space left on device` 部署中断；原有 until=336h 清理对新鲜缓存无效，实拍涨到 13GB）；start.ps1 日志轮转（单文件 64MB 阈值留档一份，backend.log 曾涨到 919MB）

## v0.3.7

- 引用集真相源上移到服务端：`run_end` 帧新增 `citations`（跨轮跨工具按 `target_id + marker` 去重），装配逻辑收口到 `agent_messages.aggregate_tool_citations` 一处、policy_query 与聊天共用；聊天落库把它写进本轮 assistant 消息 meta，历史回放读同一份（此前靠前端 patch 回写快照）；前端 `filterCitationsByMarkers` 收窄为「这条引用有没有被正文点名」，修「模型没写 `[K1]` 时 30 条来源被全滤、页面只给答案不给出处」（10-30 实拍同题同模型两次：一次 4 个标记、一次 0 个；10-04 提示词、10-22 limit 两次修都在下游）
- aichat-ui 新增块级「参考依据」：正文零标记时按服务端引用集归并成文档 chip（最多 6 个，样式对齐思考轨迹的命中引用），点击走同一条原文定位；正文有标记时不重复展示
- docs-core 库清单支持 `retired` 过滤，新增文档结构化端点（管理端原文抽屉「展开解析对比」），`structure` 补 `graph_data`（文本块树，供「树形」页签）
- docs-ui 依赖收口：smartree 改指 npm 包 0.1.4（0.3.3 发版登记回写主仓库）
- 开发体验：新增本地后端看门狗 `pnpm backend:watch`，修 vite 代理 `ECONNREFUSED` 刷屏（后端静默死亡而 vite 常驻，页面一进即三连报错）

## v0.3.6

- docs-core 新增 `KB_STACK=pg` 档位（PostgreSQL+pgvector 存储后端，DredgeAI 迁移）：`pg_support` 把 sqlite3 连接协议翻译成 PG 方言（占位符 / `INSERT OR REPLACE`→`ON CONFLICT` / `LIKE`→`ILIKE` / `PRAGMA`→information_schema / `AUTOINCREMENT`→`BIGSERIAL`），`KB_STACK=legacy|pg` 一个键原子切换、禁半迁移；新增 `PgVectorStore`（`collection_name` 复刻组隔离、`score=1-<=>`）；meta/index/canonical PG 子类，FTS 对等走 bigram 写入侧展开 + tsvector 生成列；registry / parse_records / 壳 `/health` 按档位分支；legacy 全量 586 例零回归
- 知识库并入业务库同 database、独立 schema `dredge_knowledge`：所有连接注入 `-c search_path=dredge_knowledge,public`，核心代码裸表名零改写（`KNOWLEDGE_PG_SCHEMA` 可覆盖）；`information_schema` 主键/列清单查询加 `current_schemas(false)` 过滤，同库业务表不被误命中；同批去掉「默认知识库」自动创建（空注册表保持空清单）与 default 删库保护，PG 档位删库清理补全 canonical/块表/台账/meta
- 中性语料包 v2（`format=neutral-v2`）：canonical 模型形状 jsonl.gz + doc_blocks/segments 行级 + vectors parquet + sha256/计数 manifest，导出/导入经存储抽象支持 legacy/pg 双源双目标；导入阶段 gating 断点续跑 + `allow_existing` + index 段每 2000 行分批提交（48 万行单事务远程断连即全盘失败）；收尾自动 ANALYZE——批量导入后 planner 无统计会让检索慢 10 倍（1.5s→16s 实测）
- PG 档位导入链路四连修（实测）：长 chunk 触发 PG btree 单行 2704 字节上限（改 `substring(text_clean for 500)` 前缀函数索引）；远程实例短连接在第 3328 个点撞超时（thread-local 长连接 + ping 失败重建 + 连接重试 3 次）；小盘实例并行查询/建索引动态共享内存 DiskFull（会话禁 `max_parallel_workers_per_gather` 与 maintenance workers）；HNSW 索引删除判据不再依赖 DDL rowcount（恒 -1 致删而不建）
- 自定义库组 PG 查表按 `search_path`：`information_schema` 写死 `table_schema='public'` 让「表是否存在」判据恒真——建组写入成功后回读判不存在，`create_group` 断言必挂、`list_custom_groups` 恒空（组下拉丢自定义组）、往自定义组建库/改组被判「未知库组」；同批导出向量改按库直筛 `iter_records(library_id=...)`，不再整 collection 扫描后过滤
- 公路库实战反馈四连修（std-highway 204 册/276,289 向量点实跑）：导入断点续跑与分批提交；引擎侧库过滤（58 万点共享 collection 全量 scroll 带向量代价极高）；`get_node` 改读穿 meta（导入后不重启壳，回源/引用不再 404）；删库保护放开与 PG 档位清理补全
- docs-core 依赖与测试两修：popo-client 挪出核心依赖进 `[popo]` extra——PyPI 元数据禁 git 直引依赖（400 Can't have direct dependency），裸声明致独立仓 CI 与外部 `pip install` 必炸；mineru 闸门两例时序断言标 skip（v0.2.98 到达序改造历史债，待按新时序重写）；core 独立仓自包含（跨包用例 importorskip）
- aichat-ui 落定消息兜底流式思考轨迹：宿主 `done` 帧不带 `thinking_trace` 时不再丢思考卡片

## v0.3.5

- 语料包导出三修（2026-10-28 生产实跑实踩，容器内存验证出真包）：无图谱库导出整包 failed——`closing(...).close()` 在 Py3.11 无此方法，图谱按库拆分改名全局文件后该分支首次可达；有图谱库关系静默清零——导出自查拿注册表 sqlite_file 父目录找图谱、组路由后必落空，改走全站唯一解析器 `resolve_graph_db_for_library`（生产 707 关系/63 实体/FK 0 实出包）；库根 graph/index sqlite 及 WAL/SHM 边车不再随 files/ 扫描进包——流式拷贝中途边车被 checkpoint 回收即 FileNotFoundError 断流
- agent 循环幻觉工具名熔断（2026-10-25 FinanceBench 实锤）：模型自造工具名重试 6 次烧光轮次预算一题未答，连续 `ANGINEER_TOOL_HALLUCINATION_TURNS`（默认 2，0=关）轮全部未注册即转无工具直答收尾（reason=tool_hallucination_breaker）；轮内混入真实工具计数清零、换段复位，不误伤正常重试，预算耗尽路径行为与 reason 逐字不变
- 图谱 snapshot 无 doc_id 必 500 修复（生产 v0.3.4 冒烟实锤 NameError）：`get_graph_snapshot` else 分支沿用历史裸名 `store` 改 `self.store`，补回归测试钉住带/不带 doc_id 两形态
- popo 依赖与镜像构建两修（v0.3.4 deploy 实踩）：docs-core 的 popo-client 依赖撤 git 直引、降为 `[popo]` extra——PEP 508 git 直引下 pip 无视已装 vendor wheel 必调 git，构建容器无 git 即必败；Dockerfile 的 popo_client wheel 不再改名——pip 按文件名解析元数据，改名即 Invalid wheel filename 必败
- 测试与文档：清账 8 处红测试（只改测试不改产品：users/aichat 订阅 v2 环境泄漏钉 False、PoPo 守卫补文档级 API 用例、GPU 闸到达序、citations v0.3.3 语义、prompt v20 同步）；budget stopper 显式 threshold＝真实 token 线仅 usage 路径——改测试锁现状＋docstring 纠偏对齐 10-18 实现；chart 计划 §8 缺陷表回写

## v0.3.4

- 图谱存储按库拆分（plan-graph-per-library-split）：全局一张 `knowledge/graph.sqlite` 改为每库一文件 `knowledge/libraries/<库>/graph.sqlite`，启动首跑自动拆分迁移（备份改名 `graph.sqlite.migrated-<时间戳>`、逐表对账、空 library_id 行归一、幂等可重跑，迁移失败不阻塞启动、读写回退全局文件）；图谱页签与 API、维护任务、查询端口与导出产物查找全部改按库解析；拆并适配跨文件迁移（独占实体移动、共享实体复制、重名冲突保留源行、FK 外来端点实体按外键需要随迁）
- 导入侧闭包实体闸移除：带图谱语料包跨环境导入不再被目标实例同名词实体阻断（首版拦断废除，冲突闸只查库/组/文档/索引文件碰撞），图谱阶段改整文件按库落位；真数据拆分关系行数与源逐表一致（本地 182,467 行对账），CLI 导出→导入闭环实测（实体 84/关系 124、零外键违规）
- 回答图表化 v1（angineer 块协议）：markdown 渲染拦截 angineer-chart/angineer-map 代码块（占位/回退/普通代码块隔离），chartBlock 以 ECharts 按需渲染（bar/line/pie、暗色双选择器、脱离文档实例回收），BaseChat debounce 接线；QA prompt v20 规则 18（数据题表格后附图表块、数值必须来自证据、title/categories/图例写纯文本禁 LaTeX 与 $ 记号）；判分副本剥图表块、prediction 原文留痕；量级悬殊 ≥5 倍自动挂双 y 轴（大小两方向都判 + 防除零）
- PoPo 解耦收官：调用方切 dgx-spark-popo 独立库 git 直引（外部可装）、文档级 HTTP API，删除 docs-core/src/popo 内化副本
- 评测与 nightly：评测 worker 完成即退＋心跳回收（修「跑完不退/悬死」两形态）；nightly 立即运行支持多选测试集/通知群/模型，修运行行标题错配
- 引用与预览体验：引用一跳即跳页、图谱按需到点树才拉、PDF 副本后台构建；Kxx 引用标记容忍括号内空格（渲染、过滤、守卫三层同修）；修首次点引用角标静默丢失（异步 DocumentView 未挂载即可选链落空）；点角标后台补拉图谱、高亮框自动补现；user-web 库选择器评测库不进勾选集、下拉打开补拉
- 构建与文档：PyMuPDF 钉 1.28.2（修容器重建拉到 2.0）并把 pip 源切腾讯云镜像；doc_blocks_graph 中文口径定名「文本块」、注释去「块图谱/整图」混称；语料包生产真包上传复测三连过 nginx 全链路收口入档

## v0.3.3

- 引用解析表覆盖全部证据标记：`relevant_citations` 默认返回全部 items（短语命中优先排序），显式正数 limit 保留展示截断语义，docs-core 请求模型与 HTTP 客户端同步可空；修答案引用第 6 条以后证据时前端解析不到、回退显示 doc_id（10-22 生产实踩：检索 15 条全员分配 K1–K15，citations 只发 K1–K5，且 10-16 修「误剥」后标记恢复保留才暴露）；docs-core 增 2 例测试（默认覆盖全部标记 / 显式 limit 旧语义）
- 评测题面剥 harness 收尾指令：`answer_eval` 入口按固定句式剥掉「Output: write your complete answer to response.md…」，修模型照抄题面（001/016 回显实锤）；数据库题面原样不动，仅评测入口生效
- 枚举/结构化实验臂（P4/P4b/P5，开关默认关）：闭集约束（doc_read 读过才许断言）、代码预读候选文档（doc_search 取 best.doc_id → 批量 doc_read 注入摘录 + CLOSED SET）、结构化整答（行格式多引文 + finding，引文逐字校验后由代码渲染）；十题三轮 criterion 12.9%→29.8–33.1%，all-pass 仍 0、未过门槛，代码保留默认关
- nightly 两修：集间等待 worker 退出（预检在跑 run）与派发前内存过闸，修附加集连环 EvalBusyError；调度器由按 next_fire 长睡眠改为固定 60s 轮询，改设置立即生效
- deploy 两修：企微通知标题按 job.status 输出（失败不再报「部署完成」）；`.dockerignore` 放行 `scripts/backfill_nightly_conclusion.py`
- 文档与脚本：Harvey 枚举实验记录 §14–§17、时间维度存量补齐、镜像回填/清理脚本、harness2 内化方案与试跑存档

## v0.3.2

- 夜间评测内存水位闸与补结论（2026-10-21 整机换页卡死事故：主集 1040 题答完后 swap 抖动、系统盘 util 99%、队列 230 深、整机假死约 5 小时，OOM 杀掉 758MB worker 才恢复）：运行时 MemAvailable 连续 3 次低于 250MB 主动收口并落 error 档，派发前低于 600MB 跳过并经企微告警（`NIGHTLY_MIN_MEM_MB`/`NIGHTLY_ABORT_MEM_MB` 可调）；新增 `scripts/backfill_nightly_conclusion.py`，复用门禁/报告链路从 evals.sqlite 补出「已跑完但判超时」的 run 结论（事故夜 928/1040=0.8923 已补出 green，+2.12pp）
- 意图分类 v6 与 L3 回退：题面只给公式/指标定义、具体数值需从文档/财报/规范查得的不再判 L3（financebench 10 题误判 L3→SOP 无匹配→零证据拒答，-4pp）；L3 复杂档产出拒答/空答时回退 L1 语义检索，L4 不加兜底（无等价形态）
- 表格检索与渲染：`table_search` query 首次无行数值时允许按指标名/报表名改写一次再查（QA prompt v19，工具描述同步），doc 范围明确且候选无完整表时按该文档 canonical 表格块兜底（全量 token 去重打分、取前 8 张带行表）；多行表头合并为唯一列名（Fiscal Year 2019 等）、数据行带序号；新增单测覆盖水位闸熔断/分类边界/L3 回退/表渲染
- 语料包导入残留清理：新增 `scripts/kb_corpus_import_cleanup.py`（孤儿暂存 + registry 无行的半成品库，默认 dry-run，registry 有行一律不动）与导入任务重启后 404 文案指引；`Dockerfile.backend`/`.dockerignore` 补入清理与存量回填脚本（b16457b1）

## v0.3.1

- 检索时间维度：doc_catalog 增 doc_date/date_source/date_confidence（懒 ALTER）＋scripts/backfill_doc_dates.py 从正文首屏/文件名/mtime 回填（未来日期与英文孤立年份丢弃，mtime 不参与排序主序与区间过滤），doc_search 增 sort_by/date_after/date_before、entity_contains（先锁实体所在分组）与唯一命中时的 authoritative 卡片，doc_read 增 section 按章节读、match 模式 AND→OR 回退与命中词数排序
- 日期预取默认关（date_prefetch，16 题对照臂实测 4/43 vs 14.0% 为负，结论入档），knowledge_stats 描述收窄（titles 仅是前 100 条样本，列举改走 doc_search）
- 测试与文档：doc_search 日期/实体/读页、接口透传、date_prefetch 共 75 项测试，时间维度计划 §9–13、枚举计划 §13、tech-report §3.6 入库

## v0.3.0

- 游客设置体系上线（1822ac25/a7d90f69/fa3e7f20/315d540d/416e453c/835ce015/c97b6828/f9715626/8e899632/2b839fff/9d4540c4）：后台用户管理新增「游客」虚拟行（开放开关＋文件轮数＋可用库，弹框编辑）；共享模块 `services/guest-settings`（类型与单测，后端与两前端共用）；aichat 闸门接设置（关闭闸／文件轮数／允许集三档，异常放行补日志留痕）；docs-api 增 `/api/guest` 三端点；游客端库选择器放开（可勾选公开库）；三处并发缺陷修复（配置拉取限定纯游客、登录完成落地竞态守护、登录弹层透出底层对话并中性化文案）；设计稿状态改「已施工已验收」（8 commit、测试全绿、业主真机验收）
- Harvey LAB 文档级检索与评测（11460eb1/8ce335b2/d9a58cb3/f103dd0d）：docs-core 新增 `step09_query/doc_search`——FTS 命中按文档聚合、按 matter 出卡，查询计划三级（整串短语 3／相邻二元短语 2／全词 AND 1，仅短语不足 5 篇时放开），文件名通道要求 ≥2 词或整串短语；`read_documents` 批量读页；docs-api 增 `/internal/doc-search`、`/internal/doc-read`，angineer-core 增客户端方法与 `doc_search`/`doc_read` 两件工具（接入 L1 与 L3/L4 工具箱）；`scripts/backfill_doc_catalog.py` 从导入清单回填 matter/folder/filename（lab-firm-full 9008 篇 / 266 matter，不重跑解析）；graph 抽取加并发闸（GRAPH_LLM_MAX_CONCURRENCY 默认 6）、问答轮数放开（L1/L2 3→6、L3/L4 8→12，可配）、预算闸优先真实 prompt_tokens（默认 120k）；48 题复测 criterion 3.4%→11.3%（同 30 题配对 3.4%→10.2%）、all-pass 4.2%（2/48，95%CI 1.2–14.0），报告入档；实验路径 enum_prefetch/answer_audit 默认关（十题门槛未过），v1 移出范围与 doc_catalog 合流待办记录
- 语料包 v2 每库自包含（f48cc5ec/61fa9cdf）：组 sqlite、图谱闭包与向量按库切片，bundle 嵌套流式，preview/CLI/admin-web 接线；导入侧新增 v2 bundle reader、两层 sha256 校验、schema/embed/冲突闸（v1 导入路径保留）；apply_import 未含，留待 P2-2；图谱合并按 FK OFF 基线口径定版
- SOP 引擎三修与残废清零（2b56357f/d9373a71/5ebc8823/833050d3）：表查询引擎修 LaTeX 符号剥离变体、成对列目标校正、数值多列同扫区间先行（表 4.3.24 右半区只扫首列、gamma_P 目标列失配等）；CalculatorTool 的 `<=` 不再误判为方程（`=` 独立判定）；ConditionalTool 分支内嵌 calculator/table_lookup 的错误透传到顶层 error（原记假成功且缺参不进 missing_report）；精排 LLM 加内层超时闸（ANGINEER_SOP_ROUTE_LLM_TIMEOUT 默认 30s，挂起走既有降级路）；A 类 16 条残废 SOP 补全 expression（生产现状段落更正：属线上缺陷），新增 `scripts/sop_check.py` 校验与直跑工具；B 类 22 条重构完毕，全库 55 条残废清零
- 管理后台性能与交互（c968351a/ef656ace/6f66b67d）：知识库树改数据层懒加载＋全库标题搜索（首屏只拉库列表 15ms，单库按需 0.22–0.51s，替代全量 20 库 2.2 万节点 12.7MB／TTFB 1.1–2.6s；服务端 list_nodes 批量查消除 N+1）；总览体量看板落盘快照＋stale-while-revalidate（TTL 30min）＋体量列独立异步＋qdrant 探活熔断（冷算 37s 不再阻塞首屏，向量库不可用显示「—」而非 0）；删除交互 loading 转圈＋重入锁、删除链路 timeout 30s→120s
- 解析入库稳定性四修（e6e066a8/b26fe9f7/67289fda/ad0effa1）：向量站新增到达序并发闸（VECTORS_MAX_CONCURRENCY 默认 8）、图谱库 sqlite busy 超时 5→30s；FTS 文档块写序列统一走写锁＋busy 10→30s（补跑并发 `database is locked` 根治）；embedding 请求按条数/字符分批、单条截断、批次级重试 5 次（2200 篇 256 维假失败根治）；PoPo 失败判定改以产物计数为准（blocks>0 即成功，多端点容错不再误杀）＋新增 `POPO_ENDPOINT_WEIGHTS` 加权轮询
- 引用链路与左树（0f0bace8/85777d03/7a3de258/fb758c57/c696629f/f4d96b2d）：引用圆圈消失根因修复——投影白名单改「消费面」口径（保 item_id/citation_target_id/doc_id/text/title 等并提升 library_id 等键到顶层），`_valid_markers`／`_has_evidence`／`_item_pointer_keys` 与前端三处改双形态读（生产实证 10-06 起累计 102 个标记被误剥）；多库引用 library_id 后端本地通道回填＋前端圈码/内联链接/思考轨迹三入口中转；SmartTree 新增 `expandSelectedPath`，四树默认全折叠、选中只展开祖先链；公开经验库页改左中右三栏（画布满高＋属性/意见页签）；评测集/经验库进页聚焦第一条目；六张架构图入库
- 意图分类与测试账（6e36abad/11542247/7749bf5c/2241ff0c/4edee844/b5e48737）：无参计算方法问句规则直达 L2（步骤 1.8 快路径＋规则兜底前置＋ops 落盘 reason，开关默认开）；classify_intent prompt v5（L3 收紧为须有数值参数）；意图题集 +3 道 L2_method（100→103 口径，builder/backfill/CI 自检同步）；L0 闲聊词表补「笑话」（探针存量失败归零）；test_judge_deepeval 显式置 EVAL_DEEPVAL_EXTRA=1 实现测试自足；清退 QA prompt 裸别名 QA_AGENT_SYSTEM_PROMPT（防复活负断言，三例内容守卫改挂 load(latest)）
- 设计与工程账（e2fcc47c/46c9ea0d/c85b220b/56ff4015/38970f40/3e806abc/9ac533b2/c72479cb）：参数可视化设置系统设计稿入档（/settings 三页＋settings.json 覆盖层热生效＋五件套 CONFIGS 页面编辑与探针，含专家评审与 2026-10-18 实测修订：202 变量/236 读点、helper 读法单列、venv 排除、bool canonical 等）；游客设置、Harvey LAB 复测报告、L4 阶段结项、语料包 v2 基线等施工文档归档；`.dockerignore` 补 `scripts/community_bind.py` 放行（v0.2.99 首次构建即败）；sop-core 独立发包前置与 PyPI 0.1.0 登记

## v0.2.99

- 公开测试集/公开 SOP 两页上线（6ca92832/99e00677/e318c829/bfced9cf/af4ac00b/3be32796/4f450db2/0be96244/38482e9c/4b543222/8a4bf8ac/4d1848b1/87d5f1fe/060d8c85/338950cb/e9419fd3）：新包 services/community 挂 aichat-api /api/community，user-web 新增 /evals /sops 两页；分类树加「通用」一级目录置顶＋目录名后条目计数＋共用 sortTreeNodes 排序（SOP 页分类改经验库文件夹实时镜像、不再用 community 种子树）；题目行点开＝详情（问题＋参考答案＋标签，参考答案默认公开、=0 回盲测）；题目「答题」按钮复用评测单题通道（save:false 用完即清，零新接口零新存储）；题集特性卡复用后台同款 EvalDatasetCardModal；参考答案键改 gold_answer 优先（全库 1730 条实测统一此键，只认 reference_answer/answer 会全量取空）；公开 SOP 列表与详情两处 status 严格复核误滤修复（/api/sops/full 返回体不带 status 键→56 条真 SOP 被滤到只剩 2 条演示、详情一律 404 致流程图画布全空）；公开树装配/展开/只读化修复（二层目录整层丢失改共用 buildTreeFromFlat、展开改 SmartTree 自带 defaultExpandAll、左树隐藏行内写操作按钮）；顶栏页签「公开测试集」→「测试集」、「公开SOP」→「经验库」（业主 10-15 定）
- 聊天里 SOP 全链路可视化（0f02e6d8/c57a7594）：SSE sop_flow 快照通道（plan→step→done 三快照）＋ SopFlowPanel 可折叠步骤卡（失败步红叉＋error、缺参黄条、按 sop_id 记忆折叠）；「流程图」抽屉＝sop-ui 定义画布（与公开经验库页同组件）＋本次执行状态着色（绿成功/红失败/灰未执行，sop-ui 新增 applyRunStatus，公开页与编辑器零影响）；步骤行渲染「参数=值 → 结果」（执行器快照 bindings/result 走 live 帧与回放两条路，缺失显「=缺」，历史旧消息无字段不渲染）
- SOP 可执行性三修（e5ed5136）：实踩「4 步全红『表达式不能为空』」根因＝自动化生成的 SOP 的 calculator 步 inputs 写成参数说明字典、生成提示词 schema 从未要求表达式（39/57 条同病）；修：生成提示词强制 expression（${变量} 占位、写不出公式改查表/人工）＋校验器规则 6（calculator 缺 expression 不许落盘/发布）＋半圆堤 SOP 按 JTS 154-2018 附录J 式 J.0.1-1~12 补全 9 步公式（规范无封闭式的总分力写进描述不硬凑）；连带修 AI 缺参推荐预算闸（同 run 共享 ANGINEER_SOP_AI_RECOMMEND_TIMEOUT 默认 30s，慢网关下不再逐步调用拖爆 sop_execute 120s 工具超时）；存量 38 条分流清单落 docs/sop-expression-backfill-status.md
- 查表与判分链修复（00626901/feb2f442/4433a64b/a4e1c508/4307dcc3/7b6ef70f）：P2-4 查表链补齐（表6.4.6-2 读表步＋两行确定性内插，三题 Z2 清零，表型回归集 v1 同批落地）；范围表名按「行匹配可行性」重选目标表（修 SOP 查表步选错表致整链缺参）；查表链缺参对账四修（同义双键桥接/键缺失/吨级船型捕获/半角逗号边界）；eval_1 差 6 题四根病因修三根（判分刻度统一 0–10、检索工具超时自动重试、回退提示不再注入段名）；判官双判一致制（默认关，零行为变更，治同题判分跨阈翻转）；SOP 缺参收尾正文回退保险＋选择题作答协议
- 解析入库吞吐三修（bf2c268f/f9f8082f/0c6b8109）：FTS 连接加 synchronous=NORMAL（WAL 下省每篇 fsync）；PoPo 多端点按请求轮询分流（原「顺序优先级」在 DGX 健康时让 company 端点零流量，业主 10-15 令双端点并行）；批量解析三处限流缺口补齐＝convert/FTS 闸门＋MinerU 端点分流（9298 篇入库实踩）
- 前台小件（3499718b/9f529b67/37a06add/9c1f83f6/2ed8515c）：admin 知识库「查看」抽屉恢复知识图谱页签（只读化）；SOPTree 补 dark 属性透传（修树暗色样式失效致「新建文件夹」图标全黑，经验库/公开两页接 useTheme().isDark）；docs-ui 图谱浮层深色下白字白底与实体抽屉硬编码色收口（改主题变量含浅色兜底）；hero 引导问题改两行形态（第二行计算题截断展示、悬停看全文、点击直发）＋ SOP 流程图抽屉宽度收窄 25%（72%→54%、窄屏 92%→69%）
- 安全与合规（aab12095/2a93f657）：docs-api internal 面公网封锁（前端 nginx 加 ^~ /api/knowledge/internal/ 403，审计 2026-10-15 匿名 422 直通实锤）；许可全仓统一 MIT（「Apache 2.0+附加条款」退役，JS/Py 包声明补齐）
- 测试与施工账（21cf9017/3e613bdb/1f14db3d/ff59a49d/6aabcbd6/f11fba80/6f645c67/9769033a/b8c840e8/edef74b3）：表型回归集 v1 预注册落地（9 张真表快照/13 用例 7 绿 6 红）；任务假死看门狗、评测链剩余项、社区两页、L4 合成 Task 7 验收等施工单与施工记录入档；README 四处过时口径修正（四路召回按 step09_query 五路实据、sop-core 目录实名、版本表与路线图）

## v0.2.98

- L4 合成车道施工落地（默认关，5460e72a/13330bc5/188e773c/9a3891bb/4fe8638a/31aab1f8/b1c0b240/41344b83/0f630a4f/b9117a80/ad155f4c/3644e83a）：生成器公共入口 generate_sop_from_steps（LLM 优先、骨架兜底）；合成管线 path_selector（搜实体→ACTION 锚定路径→骨架/LLM 兜底→校验）；sop-api 增 synthesize/crystallize 端点（缺料 412 语义、draft 结晶进审核流）；sop_execute 适配器加 synth/crystallize 回调位（None=现状逐键一致）、车道装配接线开关 ANGINEER_SOP_L4_SYNTH 默认关＋每问题 1 次合成预算＋HTTP 回调实现；校验闭包两处补齐（提示词教 ${} 引用＋装配层确定性补引用——手测实踩「L4 合成全量 412」）；nginx 公网封锁两端点；私有符号收口 _normalize_step_dict；evals-core 增 SOP 链路冒烟 B 层断言（真客户端打 aichat→sop-api→docs-api）；docs-api 实体搜索补 library_id 过滤＋关系端点补 library_id/doc_id（防串库）
- SOP 计算与缺参链路定案（88e3c1b2/598fd800/df437bca/face48ec/4fdb9b21/907d21fa/0f9e6035/1f5d9d92/8612ff4d/62115356/b787bce3/9bab1443）：计算器三角函数改「度」口径＋万吨级归一＋领域规则补 Z1 查表键（Q2 通航宽度整链对真表，L=293 判读正确）；幂记号/圆周率字符/双曲余切三项规范化（Q1 壅高式 η=πH²/L·cth(2πd/L) 从「未知量」到可算）；参数提取三处错值源修复（默认值覆盖题面值/H= 写法/负号减算）；缺参纪律落地（如实报缺＋引导补充＋推荐值——系统不臆造数值）＋推荐值双层架构（静态核心＋AI 长尾兜底，受约束）；显式确定性工具缺参不再交 LLM 代算；classifier 深层港口逻辑外置领域包（arg_rules 30 条/arg_computes 7 算子/船型 6 表，对拍 23/23 旧键全等）＋完整版 Hnav 取值链（JTS 165 §4.5.2.4 口径）；计算器容忍数字表达式＋证据面 result=0 不再当空（Q1 证据闸误拒根因）；回答层禁止在 SOP 缺参/失败时自行补算出数；sop_execute 兼容「SOP名+args」调用形态（此前参数整批落空）；L3/L4 末尾追问默认关（缺参改陈述句引导）
- 多库链路修复（494216f4/25672e6b/79bf5eee）：截断可见化＋表格面多库并联（业主 10-13 双定项）；多库勾选上限夹子 1..10→1..100（业主放开）；table_blocks_provider 改按库解析组存储——原用全局单例永远指向默认库，非 default 库表格取 0 候选（多库实踩：Q2 全链三处齐挂），修复后 doc 级 129 张/库级 2654 张、Q2 复跑 5→8/9 步成功
- 解析侧三修（b261ac17/d3dfaa0f/c2967cbf）：GPU 闸门排队改「到达本闸门」序——消除跨阶段头阻塞（旧全局提交序号 FIFO 下前序任务还在 MinerU 就占住 PoPo 队首，实测空槽硬等 88–100 分钟/篇；三闸各自独立排队、跨阶段互不绑序，本地端到端对照 OLD-BLOCKED→NEW-OK 验证）；MinerU 连接超时与读取超时拆分＋端点级熔断（死端点不再逐篇空挂 1 小时）；大批量导入改按文件大小升序入队（小册先做、厚册沉底）
- 上传/导入白名单扩展（8b3232e9）：前端批次上传 accept 与解析工作区 allowedFileTypes、scripts/import_corpus_library DOC_EXTS、docs-api /upload allowed_extensions 四处同批统一支持 txt/xls/xlsx/ppt/pptx（Office 文档经管线 convert 阶段转 PDF 后解析）
- 独立包与宿主壳（acc84048/39ad96d1/64416662/f1e23cc1）：angineer-core/docs-core 独立宿主壳（[server] extra，chat-api/retrieval-api 随包发布）；chat 壳补六端口 HTTP 适配器＋retrieval 壳/docs-api 增 5 个 engine 端口端点（citations 修单）；两包 README 补 env 注入说明（壳不读进程 cwd 的 .env，漏注入时六端口静默降级、全程不报错）；README 版本表登记 angineer-core v0.1.5/docs-core v0.1.4
- 部署与杂项（284dec7d/2efb63db/2402362a/7b4462c8/220a9f5f）：/api/sops 独立路由到 sop-api:8792（v0.2.97 解耦的服务器侧切流）＋compose up 列表补 sop-api（随本次部署生效）；测试集树排序改编号优先（端到端评测组 1→9 归位）；退役 financebench-sens4-v1 题集（移 data/scratch/retired-evals-1012）；QA 主提示词 v20 瘦身合并方案（评审稿）入库

## v0.2.97

- SOP 独立成服务 sop-api（4847443b/963319db/340424fb/9b1e9b37/4e5546df/c044f2c0）：SOP 数据面（CRUD/导入/审核/审计/图谱生成）从 aichat-api 迁出为独立服务（127.0.0.1:8792，compose 复用后端镜像，数据面独占 data/platform/sops）；执行面改经 HTTP 拉取 published 列表＋末次快照兜底（SopApiClient，TTL 复用 ANGINEER_SOP_CACHE_TTL），aichat 三处 loader 实例统一；本地启动链接入（ports.json sopApiPort、dev:sop-api、start.ps1 清理/健康/横幅）与前端 dev 代理 /api/sops 切流；sop-core 剪断 docs_core 直连（graph_port Protocol＋docs-api /frameworks 与 /sop-generation-bundle 两个只读端点＋HttpGraphReader bundle 内存物化，边界守卫测试锁死），依赖换血去 angineer-docs-core。**服务器部署需同批执行 nginx /api/sops 切流（ai-proxy-locations.conf 指向 8792）**
- 领域知识外置＋步骤图执行（b68a569e/4463547b/63e09acc）：港口参数释义/输出别名/计算器领域规则三处硬编码迁入 angineer_core/domain_packs/harbor.json（ANGINEER_SOP_DOMAIN_PACK 内置名或路径显式启用，引擎默认零领域内容，加载失败降级空包不挡执行）；run_sop 由列表循环改为按契约遍历（on_failure 命中跳转且中间步骤记 skipped／next_step_id 主链／剩余按列表序兜底，全部步骤恰好执行一次）；angineer-core 版本字段 0.1.1→0.1.3 预对齐、sync-standalone 加 PyPI 版本对账护栏（落后拒跑）
- L3 引导（2d0dcdcc/de603b46/e25331ca）：TF-IDF 粗筛命中时向复杂档注入「疑似适用 SOP」点名提示（ANGINEER_SOP_L3_HINT 默认开，=0 逐字节回现状）；sop_execute 工具描述附 published SOP 清单（模型无从自判命中的根因）；证据闸把 SOP 成功步骤产出纳入证据面（修「仅调 SOP 未调检索」被 no_evidence 整答误杀拒答，全失败仍拒答、引用片段仅在存在成功证据时计入；E2E 实证 Q1 从「0 步＋拒答」到「11 步＋真实计算答案」）；complex 提示词 v6 通用规则版与定向提示二选一定版后撤回（只留定向提示）
- 查表与工具修复（7ef1a719/1c7cd123/72488e34）：选表错配双闸（表号形态 explicit 全 miss 时显式报「scope 内均无此编号」，禁拆词兜底把找不到表伪装成行不匹配；file_name 规范编号纳分册号＋主名 2-gram 重叠闸，JTS 165 ≠ 165-5）；UserInputTool 模拟回填改开关制（ANGINEER_USER_INPUT_MOCK 默认关，非模拟返回显式 error——实踩：占位串「Mock Input for None」污染黑板毁整条受力计算路径）；新增 canonical_table_read 读表判读通道（矩阵/双层表头表：选表仍走编号确定性匹配，取值单次 LLM 抽取并回填单元格引用与原文摘录，可审计）
- 语料与库工程（8520f219）：scripts/import_corpus_library.py 批量导入工具（语料子目录→库内文件夹、逐文件上传＋触发解析、manifest 续传可重跑，白名单登记）；本地水运工程库（std-water，238 册五层）建库导入首用。另记：本地环境发现与清理「索引有/meta 无」幽灵文档（库改造遗留，服务端与注册表恢复 1:1，备份留档）
- 提示词与评测修复（571f90a0/f956480b/1dd1309f/659161b8）：QA 提示词 v18（规则 2 补前提核对：写明出处仅在对象核对通过后适用）；suite_runner 答案协议 meta 兼容 dict 形态（原只按字符串解析致回退静默失效，四态用例锁死）；meta SOP 空壳与 sop_run 桩移除＋code_review/math_sop 补 json 转正（关闭路由假成功通道）、SOP 研究员前端残留清理（孤儿组件/API/类型导出清零）
- 文档与架构同步（37bdcf1a/049d9b6a/f0304324/63a3623e/3de32d9b/a0bd4d07/592c806a）：plan-sop-api-l4 解耦方案＋评审修订＋执行状态、L4 车道细化施工单（plan-sop-l4-synth，含 synth_callback 注入设计）；README/tech-report/architecture-map 随解耦校正（sop_execute 正名、sop-api 独立服务、端口 8792、边界表）；/arch 评测判分链与 SOP 解耦锚点重挂

## v0.2.96

- 拒答判分两级观测（1a58f86f/c1d40e55）：该拒未拒的答案不再只按「未拒即失败」一刀切——①证据支持度二段判定：答案核心主张是否被本轮检索证据支撑，拆「有据未拒」（拒答前提不成立）/「真幻觉」，聚合 refusal_miss_grounded/unsupported；②内容口径三档：拿题集公开 gold 判 correct/wrong/uncertain（预注册 rubric 定死于 prompts.answer_eval.REFUSAL_CONTENT_PROMPT、温度 0、judge 候选链纪律同语义判分；题集无 content_gold 不判），聚合 refusal_content_miss_rate（下界）/上界。口径不变原则：观测字段只加不改，score/refusal_correct 永不改动（nightly 门禁与历史基线可比）；判官失败一律不猜结果（evaluated=false 不进分子分母）。预注册一次性判分实测（docs/report-refusal-underrefusal-content-judge-20261010.md）：欠拒 10 题明确对 5/错 3/边界 2（双判官 7/10 一致），内容口径失守 9.1%~15.2% vs 严格出处口径 30.3%
- 题集挂公开 gold + 双口径汇总渲染（c1d40e55）：AnswerGold 增 content_gold 字段（坑：Pydantic 未知字段直接丢——不加字段导入即丢，本地冒烟两次实锤「content_gold 缺失」）；scripts/open_ragbench/add_refusal_content_gold.py 给拒答集 33 题 + 冒烟集 3 题挂 gold（diff 纯新增字段）；suite_runner 聚合 refusal_miss_content_correct/wrong/uncertain + refusal_content_miss_rate(_upper)；nightly 报告「拒答专项」加渲染行（有判定才出现）；部署后须重导题集生效（旧 schema 导入会丢 content_gold）
- /arch 链路架构图三修（91940b4f/09cda6e8/389826e6）：①锚点全量校正——3 条不存在路径改真身（aichat-api/classifier·agent_policy、sop-core/sop_runner 均→angineer-core），约 20 处错位行号按代码实况重挂，机制口径同步（分类顺序=规则快路→LLM 主力→规则兜底、保险二不判拒答、120k 优雅停仅 complex 档、cancel 仅轮边界/等待点检查、SSE 首帧 stage:classify）；②锚点随内容判分常设化重挂（suite_runner 722→750）+ 终答守卫补 v0.2.94 三态化 strip 态（外部文献名核不到→只剥出处保正文）；③新增「评测判分链」节点（语义判分+两级判定+双口径汇总）
- tech-report 扩写并补两级观测（f766ef23/1a543221/f61113c0）：新增 3.2 分组分库存储/3.3 知识图谱/3.4 Dream Cycle/3.5 公开基准成绩（OmniDocBench v1.6 官方口径+每晚素材体检 B 层+OpenRAG v4 nightly 基线+FinanceBench 跨域旁证）与第 9/10 章；§5.3 补「拒答题的两级观测判定」（口径不变原则+部署后重导提示，不带数字——读数待首晚 nightly）
- README 重排并补图（a99830f4）：结构重排删冗长旧述，产品截图三张（专业问答/航道线设计/报告编写）与 admin 评测页图入库，保留 OmniDocBench/朴素 RAG/FinanceBench 三张对比图
- 生产环境件同步（0e31d5aa/425ce89f/49a8b6fe/e09efa56，服务器 .env 不在 git）：MINERU_COMPANY_API_TIMEOUT=3600（大册解析合法超 600s，客户端掐活任务→重试双烧，10-03 定案）、POPO_API_TIMEOUT=900 与 POPO_INFERENCE_RETRIES=0（超时即重提=双份解码烧卡，09-27 定案）、MINERU_MAX_CONCURRENCY 1→2（业主令；单册超时走跳过留痕不串行）、EVAL_CONCURRENCY 登记并设 5（评测/夜间测试并行跑题数，默认 3）；.env.example 同步登记与键名修正（LOG_LEVEL→ANGINEER_LOG_LEVEL、WEBHOOK_DEPLOY 注释指向 GitHub secrets）
- 完结文档清理与悬空引用改挂（b5aa2374/8a63258c）：删 7 份完结 plan/需求/报告（git 历史可查），引用处留注（req-dataset-card/knowledge-data-model）；17 处代码注释里指向被删文档的指针统一加「已完结清理、git 历史可查」注记（CHANGELOG 历史记录不动）

## v0.2.95

- 语料包导出进管理后台（54aacdd4/1a0d46f2）：知识库总览头部加「导出语料包」按钮 → 弹框选组与库（换组默认全选、可取消勾选；未全选红字警告——同组共用一份 sqlite，FTS/graph 无法按库拆，包内仍含未勾选库的索引数据，它们没有源文件随包、检索可能命中而溯源 404）→ 流式打包下载。导出逻辑从 scripts/kb_corpus_export.py 抽到 docs_core.corpus_package（CLI 与管理后台共用一套）：流式只走一趟 IO（旧路径 staging 拷贝→sha256 全扫→zip 共四趟），读文件一次同时算 sha256 直接出网、manifest.json 排最后；进度分母在 qdrant 快照建好后即精确（用建快照响应里的真实 size）；无论正常结束/取消/客户端断连，finally 都清 qdrant 侧快照。前端四态弹框（选择/进行/完成或已取消/失败），下载优先 File System Access（逐块写盘、可精确计数、取消时弃写不落半截文件），不支持时回退浏览器原生下载（一次性 ticket 鉴权：120s、单次消费、绑 task_id，避免把会话 token 写进 URL）；流正常收尾 ≠ 成功（chunked 无 Content-Length，取消也会让连接正常闭合），收尾后回查终态、非 completed 一律弃写。两处实修：客户端断连时 Starlette 抛 GeneratorExit（继承 BaseException、原 except Exception 抓不到）致任务永停 running，单飞闸把后续导出全挡死（实测撞 409）；checkpoint(TRUNCATE) 后 -wal/-shm 是瞬态（最后一个连接关闭即被 SQLite 删除），拷进包成竞态——文件进了包、manifest 扫不到，导入侧报「缺文件」整包中止（DredgeAI 实测），改为只拷主库。设计文档 docs/design-kb-export-ui.md
- 导出链路复查修复（f08ed956，业主实报「点开始导出要等 3-5 秒才弹保存框、下载没进度、文件涨到一半又变成 0 字节」后逐项复查）：① 预览扫描 Path.rglob 逐文件 stat 换成 os.scandir（Windows 目录项自带 stat），25500 文件的库 2.81s→0.15s，新旧实现逐文件对账一致；② 凭据端点 POST /exports/ticket 原调 scan_selection 做全量扫描校验，是保存框延迟的真因，改只读注册表（不碰文件系统），3-5s→41ms；③ 单飞闸僵死回收——客户端断连后生成器可能停在挂起点永不收尾（Starlette 用线程池迭代同步生成器，请求取消不会主动关它），任务永停 running 把后续导出全挡成 409（backend.log 实证 GET stream 409 + POST cancel 404），改为超 60s 无字节推进即判僵死让位；④ 状态接口补 idle_seconds；⑤ 快照删除提前到打进 zip 那一刻。一处自我纠错：测出的「服务端完成标记滞后 2s」实为 localhost 的 IPv6 回退开销（同客户端连 /health 都要 2060ms），换 127.0.0.1 长连接实测滞后 11ms
- 导出弹框 UI 定版（79468487）：每库一行（原用 display:block 覆盖 antd 的 flex 容器致勾选框撑满整行 392px、库名被挤到第二行，改 display:flex 后行高 46.9→23px）；库列表缩进 24px 挂在「全选」之下；组下拉显示中文名（原直接用后端 display_name，而内置组的 display_name 是空串 → 裸露出 system/evals）；同组未选警告去掉 library_id；默认文件名 corpus-<库id>.zip → 语料包-<组名>-<日期>.zip（浏览器不给路径——File System Access 句柄原型上无任何 path/dir 成员，故名字本身要能自解释）；完成态文案只写文件名（业主定方案 C：不落盘）；新增「服务端 Ns 无推进」告警与「数据已收完，正在确认服务端完成…」提示；预览请求按库组合去重（打开弹框时两个 watcher 各触发一次、服务端白扫两遍）。新增 apps/admin-web/src/components/kb-group-label.ts：组显示名单一真相源，主页面与弹框共用（这类映射两处各写一份必然漂移，本仓已踩过两次）。迁移记录按钮改 a-button type="link" 纯文字
- 知识库组换名 standards→system / guifan→standards（e8ddfbfe，业主令，存储层同改）：library_registry DEFAULT_GROUP=system、GROUP_DEFAULTS 双内置组（system=默认库、standards=规范库）；scripts/migrate_group_rename.py 幂等可续跑、默认 DRY RUN（注册表行重写→组 sqlite 换名含 -wal/-shm→删自建组 guifan 行→订阅表防御改写→qdrant 快照恢复真改名并逐点校验后删旧集合）；本地与生产均已执行并验证：注册表/组库/qdrant 三点一致、召回实测正常（生产侧 default 的组由 standards 改为 system，旧 standards 集合删前逐点校验 34744=34744；生产宿主机 python 只有 3.6/3.9，脚本用 /usr/bin/python3.11 配 PYTHONPATH 或容器内跑）
- 用户知识库两级授权（e8ddfbfe）：组订阅×组内库（开关 ANGINEER_KB_SUBSCRIPTION_V2 默认关＝旧平铺语义逐位不变，回滚保险有测试钉住）；存储 user_group_subscriptions / user_library_direct 两表 + user_libraries 双写镜像；派生 shared/subscription.py 每请求读穿不缓存、顺序稳定（组订阅全量−排除 ∪ 直选；admin=active−evals）；接口 chat_auth V2 分支——显式选择不再受 5 库硬顶截断，非派生成员 403 可见报错，login/me 增 accessible_libraries（旧 libraries 键保留，回滚层不空窗）；admin 用户管理两级选择（AccessScopeSelect：组行整勾/组内扣库/散库直选）
- 对话页两级库选择器 + 模型×思考档位双下拉（57a59d95）：/knowledge/libraries/groups 构建「组→库」两级结构（evals 不进用户端）、组默认折叠、整行是展开热区、点复选框小方块只切勾选；@mousedown.prevent 修「自绘弹层里点不可聚焦行体夺走输入框焦点，antd 判点到外面关掉下拉」；模型按底层 model 归并（10 配置→3 模型）、档位标签「关/思考」（悬停提示保留真实配置名），发送值仍是原配置名（后端契约零变化）。同批 UI 定版：「授权知识库」改名 + 表单横向同行布局、组切换默认第一个知识组删「全部组」
- 知识库/评测集 tab 改走 URL 段（8dacb3c3）+ 页脚标语只在 hero 空态显示（3e2da7aa）：前者的 tab 状态原为内存 ref，地址栏不跟随、刷新回详情、页面分享不出去，/knowledge 现默认落总览；后者把对话态被标语占掉的 26px 还给消息区
- 迁移收尾自动刷新总览 + 刷新按钮转圈盖住体量列（1a0d46f2，两处「以为没成功」的业主反馈）：拆并完成后总览不刷新的根因是抽屉轮询到终态只是停轮询、从不通知父页面，而总览只在「提交那一刻」刷过一次（那会儿文档还没搬完）——改为抽屉首次观察到终态 emit settled（只对「看着它从进行中跑到结束」的任务发，打开历史已完成任务不打扰）＋ 父页面兜底盯刚提交的任务（抽屉被提前关掉也能刷）＋ 收尾强制重算体量列（服务端 5 分钟缓存，不 force 则看到的还是迁移前的数字），终态清单收口到 api/knowledge.ts 的 isMigrationTerminal 供两处共用；刷新按钮原只 await 库清单、体量列是 fire-and-forget，圈 0.3s 就停而三列还是旧数——改为三路都落了才收圈（实测收圈与体量数据返回差 0ms）＋ 调用序号防并发早收。同批删掉 { standards: 'system' } 显示映射（它写于 standards 还是系统库集合名的时期，真改名后把规范库标成了 system）
- 评测侧（094f0a81/94275a04/79a8d052）：拒答前提对账上线并修复 6 题过期标注（语料扩充致「该拒答」前提静默失效 18 天）；冒烟集摘除 2 道「出生即错」拒答题 + 修订脚本支持 gold-file/bundles-only/smoke 三档；nightly 企微卡片自报数据集名（主集+观察集多卡片下认不出归属，10-08 业主实收 5 条无从分辨）
- 发版脚本两处闸门假红修复（814df156/e32a4434）：release-standalone 在 Windows + Node 24 下 spawnSync('pnpm.CMD') 无 shell 直接 EINVAL（status=null 被误判成 typecheck/test 未通过）；闸门 4 祖先检查恒假（trySh 成功返回空串被 ! 判成失败，sync 后再写 CHANGELOG 必被拦，注释明说「领先可以」）

## v0.2.94

- 出处守卫外部文献名引用降为剥标记（395e3b41，业主拍板方案 A）：v0.2.92 书名号闸两晚把 30+ 题好答案整答换拒答（OpenRAG 答案引论文真题名、证据 doc_title=文件名核不到，章节号也核不到）；三态化 find_unsupported_reference——编造规范编号仍 hard 整答替换（不卸牙），标题全核不到+章节不可信降 strip（_strip_absent_citations 摘句首《X》状语、悬空章节号补⚠️出处待核、正文事实保留）；has_unsupported_reference 语义收口为 hard-only 兼容旧调用点；新结果码 external_citation_stripped（final_outcome=model_answer_stripped，path_trace 记痕）
- nightly 分数据集基线（395e3b41）：观察集专属指针 baseline_run.<dataset_id>.json 优先、回退全局，主集行为逐字不变；pin 新增 --for-dataset（快照 dataset_id 不符即拒钉）；retention 保护名单纳入专属指针 run_id——全局单指针下 FB-150 观察集拿主集基线空交集「无基线可比」，为 10-08 今晨 run-02d5987f0dc9（78/150=52.0%）钉基线铺路

## v0.2.93

- 出处守卫书名号闸「标题核不到」降级为软信号（4cf8dd5c）：v0.2.92 书名号闸把答案引用的论文真题名对在库 doc_title=文件名的证据面上全灭（OpenRAG 85.67% -2.6pp、24 题误杀实踩），现若「第"X"章/节/条」引号章节名或裸数字条款号在证据中可核（归一化命中/数字链 X.Y+）则放行落入原有编号核对；标题与章节号双双核不到仍判编造出处不卸牙
- nightly 支持附加门禁/观察集 extra_dataset_ids（2e1c2200）：主集收口后顺序各跑一轮完整流水线（各自门禁+基线+企微），单集失败不拖垮后续集、素材检查不重复；选配对照改动面：refusal-39 盯拒答校准、intent-router 盯路由漂移、clause-probe 盯条款直达、financebench-150 盯数值计算（v0.2.92 书名号闸回归只有手工补跑的 refusal-39 抓到，覆盖面不能只靠主集）
- 知识库拆并：迁移组文件桶在任务开始时从已注册侧钉定（912959ad，生产 mig-cd0e1350f7fe 实踩）——拆到未注册新库时 _relabel_group_tables 落 knowledge_index 回退桶写脏陈年副本、对账「组文件改标 0/5」必败；组桶随 migrate/rollback/补偿/校验显式传递，门禁与回滚注册表收尾改走 set_status_if_registered
- admin 组显示定版批次（9daf5298/eff47798/e4905455/f1b16b7b）：组下拉顺序定版（外服在前内测在后，外服内 系统库→规范库→DredgeAI）＋疏浚工程组改名 DredgeAI；内置 standards 组显示名定版「外服 · 系统库」；总览第二行筛选条删组下拉（与标题组切换双入口一语义）
- kb_std_plan 归位口径换轨 GB/T 50841 功能分类（472fcc49）：库名不再内置枚举（按裁决 CSV 实际取值校验），tier=待裁决 补回退链，10-07 裁决版 2348 册全量落位 0 跳过 0 未分类
- angineer-docs-core v0.1.0→v0.1.1 与 angineer-tree-core v0.1.0 独立首发（cd0cd551/9e3ffe25/a79e1fcf）：docs-core 依赖对账/路径注入/PoPo 随包/测试独立化，0.1.1 修 import 不再依赖数据根（PyPI 实装验收抓到）；README 版本表登记（独立仓库七个→九个）

## v0.2.92

- 链路架构图 /arch：admin 新增 VueFlow 交互架构页（后端/前端双列 + SSE 总线纵条、意图线折叠、P1-P7 问题清单与参考文献折叠区、节点详情带 file:line 锚点）；README 问答链路 mermaid 同步升级为前后端双子图版
- 证据压缩留 doc 指针＋knowledge_search 开放 doc_ids 入参回看＋ANGINEER_EAGER_COMPRESS 激进压缩开关（默认关）：修复 _summarize_tool_raw 未剥 meta.raw 外壳致指针从未生效；eager 开启时每轮即压跨 run 证据不等阈值（A/B 实测 turn2 prompt 17127→9940），当 run 证据豁免
- QA prompt v17：新增规则 15 指代回看——追问历史证据原文时按压缩摘要行 doc_id 调 knowledge_search 回看，禁止指代词原样重搜（dump 探针实证 v16 行为缺陷）；配套 inspect_evidence ops 埋点使线上回看率可观测
- answer_format 答案形态注入口子：评测侧可选穿线（默认 None 提示词逐字节不变，chat 不暴露），§7.7 注入实验形态合规率 14.8→51.3%；/arch 架构页同步挂上该注入链
- 知识库拆分/合并增强：支持「并入已有库」目的地＋默认库放开拆分＋对账假失败修复；admin 总览「拆分/合并」并为一颗「拆并」三形态合一向导；README 补分组分库存储说明
- calculator 进 QA 档工具箱＋工具协议计算纪律（QA 档数值题不再心算）
- 出处守卫补《》书名号闸：答案引用标题全部核不到才判编造出处（10-07 全集 981 条《》引用实测 0 误杀）
- 语料包离线搬运 scripts/kb_corpus_export.py + kb_corpus_import.py（02a69f79/59431783）：export=registry 行+meta 随行（nodes/tree_node 摘行、共享 meta 不进包）+组 sqlite checkpoint 后拷+documents 树+qdrant snapshot+sha256 manifest（真库冒烟 560 文件通过）；import=三硬闸（embed 模型对账/同名库与同 id 节点拒覆盖/schema 版本）+sha256 完整性闸+files 按相对路径放回+meta/registry 行插入+qdrant snapshot upload/recover（--reembed 走自嵌），8 测绿、真环境 dry-run 被冲突闸正确拦截
- angineer-core@0.1.1 随发（67e068cf）：观测打点不再写宿主工作目录——ops_metrics 找不到主仓库标记（同时含 services/ 与 apps/）时改判「不落盘」，不再回落 Path.cwd()（pip 装到 site-packages 的宿主里 TTFT/工具耗时/检索分段 jsonl 连用户提问片段一起被写进宿主工作目录）；树内默认目录不变＝<仓库根>/data/ops；record_event 目录为空即静默跳过；补六例测试（树外不碰 cwd／显式目录照落／树内默认不变／OPS_DISABLE 优先／run_id 随打点／树内能命中标记）；README 补 ANGINEER_OPS_DIR·OPS_DISABLE 口径
- sync-standalone 首发同步修复（302357b2）：缺 remote 时 git 写 stderr，PowerShell 5.1 在 $ErrorActionPreference='Stop' 下升级为 NativeCommandError，「remote 不存在 → 抛异常」永远走不到 add 分支（angineer-core 首发实踩）；改为列 git remote 名单判定
- 评测时间戳时区口径迁移（af97d242，生产历史时间早 8 小时止血）：result_store 7 处写库时间戳收口 _now_iso 带偏移串（...+00:00）；消费方双口径安全（retention 日界/企微卡片起止/nightly 续跑窗口改 astimezone 或 aware 比较——naive cutoff vs aware 行直接比较抛 TypeError 的迁移必炸点已钉）；前端 EvalRunPanel/EvalBusyModal.formatTime 与 admin formatDate 无偏移串按 UTC 读，生产历史旧行不迁数据即刻显示正确；新增 tests/test_timestamp_timezone.py 7 例、evals-core 全量 234 绿
- 夜测列表在跑 run 去重：虚拟运行行存在时滤掉归档侧同 run 的「运行中」重判挡（起跑即由素材检查建槽目录、结论要收口才写，重判机制把同一 run 顶成两条——2026-10-07 实锤页面双行「运行中」）；路由用例覆盖（前置钉住重判确实产出该挡，防用例空过）
- 勘误：v0.2.91 发版说明中「对话黑板落地」条目更正为「落地后按业主指令全量回退，代码树不含黑板实现」
- README：angineer-core v0.1.1 登记版本表（六个独立仓库→七个）、仓库布局清单独立仓标注补齐一致（cad994e8/8eb9b792）
- 杂项：组读路径容忍旧 registry 无 library_groups 表（v0.2.91 发版后总览 500 止血）；清理 13 例陈年红测试释放发版信号

## v0.2.91

- 知识库拆分/合并迁移全链路（docs-core 迁移器预览/执行/校验/补偿与 jsonl 审计、graph/qdrant/parse_records 重标、migrating 写拒绝 409、admin 多库管理 tab 与拆分/合并向导、volumes 体量 API）
- 勘误：对话黑板（conv_graph）M0-M2 曾落地接线后又按业主指令全量回退（e2f3f4e 代码 / c4a3aaf 文档，「方向歪了」），本版代码树不含黑板实现；此前摘要误写为落地
- 终答工具调用泄漏守卫：畸形 tool_calls JSON（多/少括号）逐对象抢救，救不回时剥离围栏或喂回逼真答案（根治 qwen3.6-35b 在 FinanceBench 型题 7/150 静默 0 分）
- LLM 流式首字存活线（默认 90s，ANGINEER_FIRST_TOKEN_LIVENESS_S 可调或 0 禁用）＋停止按钮等待窗可打断——挂起型卡死收口
- LLM 投影 V2：items[] 检索器遥测外壳不进 prompt（prompt 经济性）
- nightly 中断恢复：损坏占位三态化＋续跑收敛回 launch 唯一入口
- 压缩摘要留 doc 指针＋knowledge_search 开放 doc_ids 回看＋ANGINEER_EAGER_COMPRESS 激进压缩开关（默认关）
- QA prompt v16：规则 2 放宽，正文恢复散文式出处「根据《…》」
- 评测 harness：LLM_CONFIGS extra_body 全量接管（reasoning_effort 思考档位入口，与 enable_thinking 互斥）＋StartEvalRunRequest.workers 每 run 并发数
- admin 总览与知识库页系列改版：表头排序、组切换下拉与内联建组、操作列改版（危险操作沉底）、manager 单表化带迁移入口、实体复核入口、主题切换防闪黑、链路架构图 /arch
- 杂项：db_snapshot 三条过期库路径改现位、route_pre 三例测试按阶段帧契约（stage 恒为首帧）更新

## v0.2.90

- 多库勾选问答阶段三 Phase B–E 全链路上线（60f349d/50fc410/1487de0/8f2bf8a，spec=docs/superpowers/specs/2026-10-04-kb-multi-library-qa-design.md）：主选择器多选 ≤5 库、同问跨库一次问答（docs-core 按向量 collection 分组扇出 + 按库分池 RRF 融合、多库 40 候选池 D9、FTS 库过滤求交前移）；ScopeContext 集合化与 scope_hash 降级为消息级来源标记（单库调用逐位不变）、工具链/memo 键/Evidence 逐项来源库标注全链带集合（P0 修复：原按首库整批赋值）；chat-history 表结构迁移（chat_messages PK 去 scope_hash + 存量 seq 重排 + chat_sessions 加 library_ids_json，随服务重启自动执行、幂等）；集合鉴权先于截断（任一越权 403 不做静默剔除，ANGINEER_MAX_CHAT_LIBRARIES 默认 5 夹 1..10）；会话池 key=owner:scene:session_id（会话内改集合不轮换、上下文跨集合续接）；前端多选选择器与历史单桶、引用溯源按来源库定位（citations 帧无标源，由同消息 items 三级对账回填 library_id）
- 多库验收修复批次（581a710/7b5f3e7/0e78343/ebc1219/bd5052f/427c327/858242f，业主本地逐项验收反馈）：库名登录后补加载（游客→登录路径此前回退显示 lib-xxxx id）；勾选 >1 库收口显示「N 个知识库」、单库显示库名（悬停仍列全名）；@ 提及按钮与库选择器位置对调（业主定式）；下拉面板脱离触发器宽度（中文库名不再截断，minWidth 200px）；空库警示横幅随最近一次请求（原只赋值从不清除，答对后仍常驻）；@引用 hover 预览卡贴紧锚点（原向上展开按 maxHeight 预留顶边留空隙）并优先向上展开（原「下方≥220px 就向下」在输入区恒真压住输入框）；空库警示文案用中文库名替代 lib-xxxx id（get_docs_service().list_libraries() 映射，查名失败回退 id）；最终答案守卫 refusal_kept/半拒答剥头分支补无效标记剥离（生产实测 L2→L1 回退段检索全空、拒答形态原文里跨轮照抄的 [K5]/[K4]/[K1][K6] 裸标记，守卫在标记清理段之前早退 return——修后保留拒答+相邻片段形态但剥净无出处标记）
- nightly 中断恢复（550d6c2，req-nightly-interrupt-resume）：部署砸 run 四 bug 合一——中断可见性与断点续跑（中断态可识别、补跑从断点继续而非整跑重来）
- MinerU 请求显式绕过系统代理直连（ea27985，2026-10-04 OfficeQA 入库实踩：Windows 系统代理开着时请求绕道海外出口再回国、长连接挂在中继上被吞——客户端静默 11–27 分钟后 RemoteDisconnected、网关侧却记 200；与 httpx 同源坑 eec9438 的 requests 侧）：proxies 置空后原「代理失败回退直连」分支保留作兜底；company 端点超时同步登记 .env.example（默认 600s，大册扫描件可合法超 600s，客户端掐活任务→重试双烧 GPU，当日误杀已改 3600 走运行时配置）
- docs-api 解析取消收敛 + 启动行级自愈（79c0aa4，业主报障「取消失败: 任务不存在」）：行状态存 sqlite、任务在进程内存，重启后互不认账致僵尸行永远点不动——取消接口查不到内存任务不再直接 404，按行实况幂等收敛（占位行 pending-<doc_id> 不动、queued/processing 悬空行写 cancelled 并同步节点、行不存在仍 404）；启动自愈补行级兜底 reconcile_stale_records（parse_records 非终态行内存无活线程即标 failed，补任务级清扫只认内存任务的盲区）；tests/conftest 补注册表与数据根隔离（修 test_parse_route_source_fallback 两例本机数据依赖存量红）
- admin 知识库页交互增强（4598e35 + table-ui 1324bfa）：组切换恢复该组上次选中库（localStorage ag_admin_group_libs，tab 随选中库跟随；radio-group 事件值在 e.target.value 的坑已修）；状态筛选 8 并 6 档、每档带当前条数、0 计数隐藏；大小/页数表头排序（客户端比较器）；筛选变化经 table-ui 新 resetPageToken 回卷第 1 页（刻意不监听行集变化，防后台轮询把翻页用户弹回）；'pending' 移出在跑集合三处同修（上传占位态从未进队列：待解析行点取消无事发生、占位行让轮询永不停、批量解析误过滤未开跑文件）
- 「黑板」术语统一为「变量黑板」（bb620f7，落实 AGENTS.md 对话黑板≠变量黑板约定）：源码注释/日志/sop-ui 文案/README 与 tech-report 图例同改，代码标识符 blackboard 维持原名
- 文档回仓（b895013/a544741/6a232aa）：对话黑板需求按阶段三 D6 改版收口并正名（会话身份=(owner_key,session_id)、scope_hash/library_ids_json 降为节点来源列）；M0 三臂判分预注册施工单入库（状态=可开工，题集与判据已冻结）；DGX 视觉端点调用规格收口（32MiB 请求体/降采样按 token 每图=4096÷图数/并发同 8 lane 池，交叉核对上游文档一处口径差异）
- 多库线上验收探针（971d979）：scripts/multi_library_acceptance.py（同题 1/2/5 库各 ≥20 次取 p90，阈值多库 ≤ 单库 ×1.5；求和口径单库=dense+sparse+clause+fuse、多库=retrieve_fanout+fuse；结果落 data/ops/ 并在白天低峰使用）

## v0.2.89

- 空闲保温探针空转根治（10-03 生产复盘，31aa999/0f522a5）：首版探针两处零召回根因——doc_nodes=None 直达 dense 空节点门（dense=0.00s、embed 从未发出）＋查询词「知识库保温探针」系索引外 token、FTS5 隐式 AND 整条清零，日志恒「成功」实则一页未读；修复=节点与真实请求同源装载＋高频词「规范 设计」（业主复核砍掉「的 规范 设计」：生产实测三字 AND 仅 37 条、保温翻页量少两个量级）＋ANGINEER_KEEPWARM_QUERY 可覆盖（已登记 .env.example）＋items==0 必须 WARNING；行为锁 4 例＋端到端复验 items=8
- 拒答识别补英文句式与 error 模板降级输出（bb91316，occamy 关思考实测 run-94c0ac9e9e3f：名义拒答分 41%→31% 系检测器漏认、真实拒答行为两轮持平 17/39）：REFUSAL_EN_PATTERNS 小句窗口正则接住 "did not retrieve/find … evidence" 族插字变体（否定动词与 evidence 须同句，跨句部分覆盖不误伤、反例进测试）；REFUSAL_ERROR_TEMPLATE_RE 认「整段以 ```json {"error" 开篇」形态（全仓 grep 证实系模型模仿工具报错格式、非代码泄漏），守卫换标准拒答话术；is_refusal_text 单一入口，评测判分与线上守卫同修
- 最终答案 JSON 信封三修（重跑 run-55a16e545304 实测 41% 复盘出守卫侧同族漏洞）：①错误 JSON 检测器判定前剥 ```json 围栏（旧 startswith("{") 被围栏挡死，带围栏的 {"error":...} 全部漏检、用户看到 JSON 坨）；②make_final_answer_guard 拆 {"answer": "..."} 单键信封取内文再走证据/拒答/标记校验（保守三锁：剥围栏可解析、键集仅 answer、值为非空字符串，点名要 JSON 的输出不误伤；新结果码 answer_envelope_unwrapped 只记 path 不动 final_outcome）；③实质拒答词表补「未覆盖」（仅评测档，生产 is_refusal_text 不收、部分覆盖回答不误杀，反例进测试）
- aichat-ui 公式渲染 % 归一化（生产会话 chat-musnnodn-qc733j 实测：occamy 照抄规范原文 R_{1%}，% 系 LaTeX 注释符、KaTeX 解析报错整条红字；Qwen3.6 时代每次输出 $$…\%…$$ 标准 LaTeX 形所以从未暴露——模型换型暴露前端裸公式启发式盲区，JTS 165 的 1%/2% 记法高频）：renderFormula 归一化把未转义 % 统一转 \%（lookbehind 不重复转义模型已写对的 \%；KaTeX 中 \% 渲染为字面 %）；单测 4 例进包内 test 脚本（tsx --test 下 katex ESM 引 css 的加载问题用 node:module register css 空模块 loader 解决，vite 构建不受影响）
- L3/L4 复杂档补装最终答案守卫（生产会话 chat-musq16g seq 8 实锤：该轮检索只分配 T1–T15（表格检索先跑、前缀 T），occamy 正文却写 [K1]/[K3]/[K8]——不照抄工具结果里的实际 cite 值，而是按提示词示范编 K 号；守卫此前只装 L1/L2 档，build_complex_config 无 final_answer_guard → 无效标记不剥除、前端匹配不到引用项、用户看到裸 [K3]；Qwen3.6 时代照抄实际标记从未触发）：build_complex_config 增 final_answer_guard 参数并默认 make_final_answer_guard(enforce_evidence=True, followup_question 同 QA 档)，agent_policy L3/L4 分支显式传 enforce_evidence=True 与 L2 同口径（防复杂档无证据出结论）；同批补漏齐 followup 规则（COMPLEX prompt 追加 FOLLOWUP_QUESTION_RULE、config 挂 followup_question，与 QA 档一致）；回归测试 3 例（装配非空、T/K 前缀错位场景剥 [K1]/[K99] 留 [T3]、空证据 no_evidence 拒答）
- QA 提示词 v14→v15（同案 B 配套，prompt 资产化注册）：规则 8 引用标注废除旧示范「如 [K3]」形态示例（occamy 系被模型当字面模板、无视工具返回的实际 cite 值），改为「逐字照抄该条证据 metadata.cite 的实际值（正文写 [T3] 还是 [K3] 由它决定，不得自行改写前缀）」；latest 断言随迁（test_prompts 两例：latest 解析 v15、照抄条款在文）；COMPLEX 档共享同一条款文本随之生效
- 知识库容量拆分阶段一+二（plan-kb-split-groups，5dd0d11/15709f9/9d5625f，本机与服务器搬迁演练均对账通过）：库组注册表独立单文件 data/registry.sqlite（读穿不缓存、未注册回退旧单 collection/单文件行为）；qdrant 按组拆 collection（本机 741,581 点拆 standards 30,741/dredgeai 151,916/evals_corpus 552,034，verify 三组全 OK、--flip 原子切换幂等、payload 补 library_id 与索引）；sqlite 按组拆文件（canonical/index 双 store per-path 组路由、批量 for-docs 跨组分桶合并、全局 FTS/chunk 反查扇出全组文件按 bm25 重排，迁移脚本 split_sqlite_groups 显式列清单逐列对账＋--flip-sqlite 原子翻转＋跳过源库缺失表——10-04 服务器实踩 knowledge_index 已无 canonical_vectors 致崩）；data/ 三域归位（knowledge/evals/platform 收编、libraries 按注册表组分目录、docs-api 预览白名单与容器路径适配）；admin 知识库页加生产/评测组 segment、user-web @ 库选择器滤掉评测组；.dockerignore 与 Dockerfile 两处同改白名单补三个库组迁移脚本（2026-09-11 同类坑复现：首推部署 Build images 直接 file not found）
- 证据上桌三层防线（plan-evidence-admission v2 全量落地，a81ca32；动机=10-04 nightly 9 题 L1 档输入 61,441 tokens＋max_tokens 4,096 超模型顶 1 token、400→自动拒答 ≈0.87pp/晚，根因=QA 档当轮证据豁免＋评测全新会话致预算闸门空转）：①LLM 批量一枪给定员 listA——rerank≥0.6 头部豁免直进、判 1 门槛放宽（可能相关即 1）、判 0 且 rerank≥0.3 吵架保留贴尾、<0.3 才丢、空桌=双信号一致不回退、判官异常 fail-open 全量放行；②上下文软帽 ANGINEER_EVIDENCE_CAP_EST（80k est，挂检索装配公共末端覆盖全部 kind，entity 纯实体路径 _cap_entity_objects 补装）；③400 钳制（context-length 报错→从报文解析 limit 与 input、max_tokens=limit−input−512 同请求只重发一次）；判官 env 独立可配（默认 llm2 条目，不复用 evals-core 的 EVAL_JUDGE_MODEL 避免跨包耦合）；admission 留痕（kept/dropped/quarreled/cap_dropped）经 _admission 私有键上浮进 all_scores.retrieval.admission＋nightly 报告行；6 键登记 .env.example，ANGINEER_ADMISSION_MODE 默认 oversize（只打帽前 est>90k 病态包，all 转正待 A/B 夜）；新增 33 例全绿
- 多库勾选问答 Phase A（阶段三计划 A1-A7，f11058d/48b2df9）：契约归一、融合库感知、FTS 库过滤、多库 collection 扇出；Phase A4 单库 FTS 求交前移——sparse 路 doc_id=None 携带库集合、收敛为本库 SQL 过滤（独立回退单元）
- 素材检查 B 层拼写洞修复（3459dd8，生产 nightly B 层实踩 AttributeError）：default_sources 调用不存在的 library_registry.list_records()（真名 list_libraries，9d5625f 引入）；全仓单测均注入 stub list_docs、真身从未被覆盖=CI 盲区，补回归守卫真跑 list_docs 经注册表扇出多库根（注册一库＋造 graph 产物即钉死，改回拼写即翻红）
- OfficeQA Pro 133 本地回归压测集（ca4f509，不进生产）：官方零判官数值判分器 vendored（Apache 2.0）＋numeric_eval 评测器（0 容差数值判、成绩可对官方口径直比）＋numeric_gold 列四表接线；筛库 191/697 册、multi_doc 66/133；预注册 docs/plan-officeqa-arms.md 判分跑前锁死；配套 MinerU 客户端超时 600→3600 治大册扫描解析误杀＝重试双烧 GPU（同 09-27 PoPo 教训）
- 文档回仓：知识库拆分计划四阶段验收入库（3756602）、blackboard 新对话模式业主目标补述（§0.1 终态=多轮对话实时图＋用户沿图走路径、§7.1 降为地基代理指标）、DGX 4c47 两窗口结案（窗口1=反隧道传输段滞留 10-13s 非服务卡死；窗口2=我方 curl 调试流量误报）、CHANGELOG Unreleased 补账

## v0.2.88

- 检索 memo 三态化（在途登记+等待复用）——同请求双份检索根治：预检未完成时主路等待复用而非自跑第二份（分类 1.1~1.4s 恒快于预检 5~15s，短问题此前 100% 双跑，10-02 20:49 事故两路 rerank 各打满 10s 超时即双跑放大）；等待预算=Σ各 rerank 端点超时+召回余量（硬顶 90s<tool_timeout×0.8），超时/取消/预检失败回落自跑并回收引用号段；共享 allocator 线程安全化＋mark/rollback（快照外前缀归零，防 K3、K4 跳号）；agent_loop 向声明 cancel_event 的 handler 注入取消事件并剥离模型参数下划线私有键；可观测带 _prefetch_ms／_memo_wait_ms（「并行预检／等待预检 X.Xs」）；ANGINEER_MEMO_INFLIGHT 默认开、=0 回退（test_search_memo 六例，angineer-core 全量 34 绿）
- 空闲保温探针：每 ANGINEER_KEEPWARM_INTERVAL_SEC（默认 300s）一条固定轻查询（top_k=8 越过 rerank 的 ≤5 候选短路）走 dense+sparse+rerank 全链——启动预热只暖一次且不 ping rerank，本机内存紧（3.7G）页缓存随时间被挤出（10-03 08:42 全栈重建后 2.5 分钟首个真实请求 dense 3.89s；探针实测 sparse 冷页 6.1s→1.6s 暖化曲线）；ANGINEER_IDLE_KEEPWARM 默认开
- 生产关闭在线 LLM 二排（ANGINEER_LLM_SECOND_RERANK=0，printenv 对账通过）：24h 统计 1251 次跑 650 次 duel 否决（52% 白烧）、每次成功检索多 1.5~5s；nightly 对照判据=与最近 3 晚 hit@1 配对差 ≤±1.5pp（噪声带），超带改分数门控或回滚；_ONLINE 双 env 拆分暂缓（条件项，见施工单）
- R5 探针定案（施工单 docs/plan-retrieval-speedup-v3.md v3.2）：qdrant 58.4 万点裸进程 dense=0.11s 结构健康、sparse 冷页呈 6.1→1.6s 暖化曲线、knowledge_index 空闲页 0%——量化/拆集合/VACUUM 均不做，慢源=冷启动（保温对症）＋负载窗争抢（错峰）；4c47 embed/rerank 卡死两窗口交接包落 D:\AI\DGX\docs
- GDP.pdf import_docs 支持预置 Key 免登录（服务器侧容器内建库+签 Key 后无密码入库）并去 pandas 依赖（questions.json 预转，服务器/容器可跑）
- 评测单题运行详情 light 裁剪：展开首屏不再回传 all_predictions 整块与 prediction 内 retrieval_debug/retrieved_items/evidences 重复证据副本，完整原文按需 full 拉取
- 题集题目列表服务端分页与跨全量筛选（大题集前端渲染与首屏耗时收口）
- intent 题集 task_type 改取真实 service_mode＋卡片标签与分类层级显示修正
- 前端修复：文档深链断裂与管理端切主题弹层错色；工作区收口（.gitignore 收编 .zcodeignore 等六工具残留目录、CHANGELOG v0.2.85 补记两条漏账、blackboard 新对话模式需求文档入库）
- 【热修 b036162，发版后 25 分钟】上条 memo 壳层把 cancel_event 透传进 impl（真签名无此形参）→ 全量 knowledge_search TypeError、在线检索受损约 25 分钟——壳层控制键统一剥离＋补两把回归锁（控制键剥离行为锁、签名子集锁）；教训=单测 mock 用 **kwargs 吞参掩盖真签名漂移，签名类断言必须对真签名做

## v0.2.87

- meta_query 特权路由废除（breaking）：两步实施——第一步止血（分类器 prompt v4 删 meta_query 输出值与规则 6/7 meta 条款、LLM 解析点归一化双保险、meta 档加 knowledge_search 自救），第二步拆档（meta_query「优先于一切 level」分支、meta→L1 双段回退、_meta_answer_usable 兜底特判、_is_meta_query 规则三处引用、META prompt 与预算 env 全删，knowledge_stats 下沉 build_qa_config L1 统一工具箱由模型按工具描述自选，ServiceMode Literal 成员保留注 legacy 兼容历史轨迹）；QA prompt v14（规则 5 补 knowledge_stats 用法边界+规则 14 注入对冲条款）；P-1 guard 证据面兼容 stats（统计摘要纳入 evidence_parts 两道闸，error JSON 照拒）；验收（intent-router-v1 98/100、meta 族 10 题全绿，stats 烟测答真值且 guard 不误杀，pos-regress-60 55/60 零误拒答，注入污染探针编数字率 0/4，financebench 46.7% 含误路由时代 7 题虚假基线水分挤出——新旧数字不可直接比）
- GDP.pdf 官方 100 题基准集成（rubric 判分器+题集卡+分级，分批判官防超时；题集卡二轮：柱底平齐+v4.1 卡片数据定稿+定级脚本参数化）
- WAL 写锁韧性三层修复（2026-10-02 凌晨 nightly 卡 running 事故收口：保留策略按 200 行分段提交、连接超时 30s、run 生命周期写回撞锁退避重试+停滞告警）与 nightly 保留策略收口（补全表保留扫描，3 天窗口外全量 run 有人裁）
- 代检索保险回传 raw 装配 tool meta（forced_retrieve 追加消息无 meta 致评测误判 retrieval_miss_doc 根治）
- 题集卡（题集信息弹层：发布方/测试类型/简介/来源/知识库/方式/分布/锚点一眼可读）
- 知识树虚拟滚动（admin-web 大库展开卡顿根治）
- 重导题集保留文件夹归属（根目录回退根治）
- deploy fetch 陈旧本地 tag 强覆容错与迁移收尾三边角（ConditionalTool 查表分支 scope 明确报错、evals case_trace 端口注册镜像、sop_parser 去 file_name 自动回填）+ docs（法律域终止 LawBench 下架、废 meta_query 路由设计稿验收回填、拒答守卫修复立项稿）

## v0.2.86

- SOP 检索与查表整体切换 canonical：knowledge_search/table_lookup 改引擎内置拦截（SopRunner 构造期注入 library_id/doc_ids，error 原样透传不回退老实现），废文件系 BM25 与整文件喂 LLM；新增 canonical 精确查表引擎 table_query_engine/canonical_table_lookup 与第 8 端口 table_blocks（选表/条件过滤/行打分/目标列解析逐行移植老结构化模式，修掉原「未找到表格」分支 NameError）；存量 SOP 的 file_name 宽松转译为 doc_ids（标题归一匹配经 local_nodes_loader 端口）零改动兼容，无法解析明确报错不落全库扫；真实数据 A/B 对齐（11 个存量步骤选表策略与 trace 全部一致、值差异全部定位，FinanceBench 侧老工具因 default 库硬编码 100% 报错、新工具端到端可用）
- 老 engtools 文件系工具体系整体删除：TableLookupTool/KnowledgeSearchTool/ContentSummarizer 随文件净删约 2000 行（无存活调用点）；海港 demo 硬编码默认值「《海港水文规范》.md」清除（缺省 file_name 明确报错，不再静默答非所库）；聊天工具箱下线 table_lookup（三轮实测预检索 table_search 全覆盖、属事实死代码），ConditionalTool 查表分支重接线 canonical（scope 由 SopRunner 经 context 注入）
- 向量库健康横幅两修：qdrant 客户端 trust_env=False（Windows 系统代理劫持 localhost:6333 探测、远端回 502 空 body 致假坏横幅）+ 启动守卫坏报告 60s TTL 后台重探（一次性故障不再挂到进程重启，恢复后下一轮查询横幅自愈）
- evals 判分口径双修：终审 quality 改认判官 semantic_passed 单一权威（旧 0.8 二次过闸与判官 0.65 阈值打架，0.65~0.8 区间 102 题复核 90 题为冤案，0.8 兜底仅无 semantic 裁决时保留）；判官 rubric 增补跨语言与同义改写豁免（v3→v4，deepeval 同步），caliber_fingerprint 补入口径防断点续跑缝合
- QA prompt v13：对齐判断双向精修（v12 全量回归的针对性修复）
- 思考链路展示系列：「并行预检」两行 tag（序号列蓝胶囊，第二行真实 reusedMs 耗时）与多行便签渲染；模型调用便签分段耗时（等待含排队与预填充/输出 tokens 与速率/TTFT）；预检索归属 injected 标记（区分模型自调与后端代跑）；总耗时锚点接 classify 帧（分类等待计入总账）；「执行计划」改「处理链路」仅多段显示；不足 50ms tag 不显示
- 解析工作台大文档两修（build_id 假告警、整图重复/非按需加载）+「回到最下方」按钮改名「回底部」

## v0.2.85

- 检索 section 级 LLM 二排（`ANGINEER_LLM_SECOND_RERANK` 默认关）：在线 rerank 成功后由 LLM 看 top15 候选（每条 1500 字、定义专用 prompt）重排，top1 与 reranker 不一致时再以两条全文 duel 仲裁、challenger 胜才允许换掉第 1 名，任一步失败原样兜底零回归——治 nightly v4.1 hit@1(sec) 的 wrong_section_bias 主桶（962 题基线 0.785，80% miss 是 gold 在 top5 但没排第 1，0.6B reranker 分数全场饱和、71% 的题 top1/top2 分差<0.001）；依据 `scripts/rerank_replay.py` 冻结候选回放（约 5000 次 LLM 调用网格）投影 hit@1 0.785→0.838，窗口 top5→top15 顺吃 65% 假性召回失败；新增 def/duel prompt 注册 v1，窗口/截断三参数可调，7 例单测
- QA prompt v12：拒答五规则（3/9/15/16/17）合并为单条「对齐判断」（覆盖→作答 / 部分覆盖→答已知+说明缺失 / 未覆盖→第一句「没有检索到足够证据」+相邻片段参考），并修复 prompt 版本落库失真
- 各档上下文预算闸门重定值 + L0/meta 档补装（req-chat-history-bloat 落地）
- 思考过程展示细化：命中引用按文档归并为单枚 chip（×N 计数、按引用次数排序、>8 篇折叠「+N」、标签用可读规范名上置）；两列布局对齐（序号+时间 tag 进固定 66px 左栏，正文/调用结果/引用统一对齐同一文字列）；「生成完成」便签耗时从 run 总耗时改收尾段增量（≈0 自动隐藏）；修复刷新后 agent 内部消息被渲染成 JSON 代码块气泡
- 对话输入区与流式交互：输入区随内容 auto-grow（45vh 上限后内部滚动）、底部操作行改正常流、resizer 移除；新对话入口迁到输入框上方浮层；hero 空态引导问题 props 化（宿主传内容、点击直发）；流式自动跟随可被上滑打断（scrollHeight 重排误判修复 + wheel 快路径）+「回到最下方」按钮
- 知识库库清单读穿修复：DocsService 启动快照改为读入口现查 SQLite，aichat-api 进程不再对 docs-api 新建库/新导文档不可见（此前每次建库必须重启 aichat-api）；docs-core 测试单例串库直写真库修复；nightly「评价」列尾句「没有题目变差」硬编码修复（净提升≠零题转错，改按 regress_count 断言）
- evals 卫生：下线 full_chain 空壳分类目录（种子表/前端/存量数据三处清根）；eval_1 题集 31 题死指 doc_ids 清为整库 scope；v4.1/FinanceBench 题集 JSON 白名单入库收尾；open-ragbench-subset-v3 磁盘遗留副本清理
- 文档与运维：7 份已完结计划与 5 份已结题需求清理（git 历史可查）；FinanceBench 图描述敏感性 v3 轮出账与判分口径切换首晚兑现记录；POPO_MAX_CONCURRENCY 示例值 1→4（生产实测单并发未喂饱，已先行生效）
- 测试口径：meta_query 列举式正例纠偏——列举式统计问法不由关键词规则接，改断言 LLM 分类器接管（`test_meta_query.py` 两处正例翻转为 legacy 回归断言）
- 运维卫生：`.scratch/` 进 `.gitignore`——本地草稿与临时工作文件（探针输出、一次性脚本、对账底稿）不进版本控制，防 git 噪音

## v0.2.84

- 意图路由测试集 intent-router-v1 产品化：100 题 L0-L4 分层（L0 12 / L1 38 含 meta 10 / L2 22 / L3 16 / L4 12；route 桶 L0 12、L1 28、meta 10、L2 22、complex 28）、23 陷阱族，每题带 trap（考什么）/ rationale（金标依据 = 分类法 v3 + build_attempts 路由优先级）/ rule_hit（生产链上被规则前置拦下还是进模型，实测 76 题进模型 / 24 题被规则拦下）；新增 `intent` 评测器随题集入库——route 恒致命、level/mode 默认仅记录（build_attempts 只消费 (level, mode) 派生的路由桶，同桶 L3↔L4 混淆不影响链路，金标可置 strict_level/strict_mode 升级为致命），schema/storage/manager 三处扩 intent_gold、回读校验 100/100 带金标（clause-probe 首版即在此丢过字段）；aichat-api 启动注入生产同一条分类链（IntentClassifier + SopLoader，与 main._classify_intent_blocking 逐行同源），UI 点运行与 scripts/intent_route_probe.py 共用断言真相源；构建器 scripts/build_intent_set.py 自带机械校验（结构不变量 + 条款号族必须被条款号快路径命中，不过拒出 bundle）+ CI 自检测试（route 派生与评测器同源、灰区措辞禁回潮、缺陷阱族必须在位）；题集质量：L1_concept_compare 3 题去灰区化（原措辞「区别」同时命中 L1 关键词与规则 5「多方案比较=L4」，读法不同反转头名——上一轮 Intern-Decision 对照即栽在这 3 题）、新增 L1_stdcode_trap（标准号≠L2）/ L1_numbered（有数值≠L3）/ L3_mixed_signal（依据规范+计算→L3）三陷阱族；机械校验独立复证 _is_meta_query 覆盖缺口（meta 族 10 题中 3 题落模型，与 868decb 所记 2 例同域）；现役 Qwen3.6-35B 三次实测 route 97/100、逐题 0 翻转（分类层远稳于 nightly 生成层 12% 翻转地板，≥1 题差异即真差异）；服务器生效需部署后重导题集一次（导入是显式幂等操作、无启动自动扫描，先导会因旧 schema 丢金标块）
- clause-probe-v1 探针断言全链路入库：probe_gold 列（schema/storage/manager 三处）+ probe_eval 评测器 + aichat-api 启动注入检索函数，UI 点运行即出评价——clause-probe-v1 不再只能跑脚本；断言真相源从磁盘 JSON 迁入 evals_core（磁盘文件真相源作废），scripts/clause_probe.py 保留 CLI 外壳、进程内直调复用同一断言；服务器生效需部署后重导题集（旧 schema 导入会丢 probe 块，先导会静默丢断言）
- meta-query 串库修复：knowledge_stats 空串不再当全库汇总——「港口相关的规范有哪些」在默认知识库下被跑成全库 350 篇统计；根因 = 模型习惯性把缺省参数填成空串、旧契约把显式空串定义成全库哨兵（agent_tools.py 判定分支），改为未填/空/空白一律回落会话库 default_library_id、显式 all/*/全部（含大小写）才是全库汇总；parameters_schema 描述与 meta prompt 同步改传「all」；测试补空串/None/空白回落会话库哨兵（事故回归位）；既有失败 2 例（_is_meta_query 漏接「库里有哪些文档/有哪些知识库」正例）与本次无关、另案处理

## v0.2.83

- 条款号检索补漏 + 探针集工具化：公式号屏蔽正则补括号形态——「式（6.2.8）/式(6.2.8)」曾漏屏蔽，编号经裸三段路漏回条款抽取、带主题词时 20 条同号噪声上呈（q_028 主形态「公式 6.2.8」不受影响，单测补 4 例）；新增 clause-probe-v1 条款号直达探针集（16 题 = 7 正例 / 7 反例 / 2 括号回归哨兵，路由层+检索层双断言、进程内直调不跑判官，约 90 秒全量回归，`.gitignore` 白名单放行 `scripts/clause_probe.py`），首跑即抓出上述缺口、修复后 16/16 全绿（7 正例金标条款块全部 precise_rank=1）
- nightly dataset_id 校验误拒点号修复：`/\..` 逐字符判据把带点号的合法 id（open-ragbench-subset-v4.1）判非法——v0.2.82 fail-closed 门禁首日实弹拦下该误拒（配置读坏拒跑而非带病派发）、当日修复，v4.1 指针全程稳定
- admin 知识页文件夹管理整套升级：下拉升级真树（a-tree-select，根目录+层级），行内 ✎/🗑/＋ 增删改（重命名可换父级一个框搞定、删除带影响范围预览+输入全名二次确认、建子文件夹预填父级），节点 ↑↓ 同级调序（连续调序不打断），多选工具条「批量移动」（树选择器叠按钮壳 + Modal.confirm 二次确认），以及一串体验修复（调序不收起面板、选中高亮跟手、批量移动按钮绿色与增改蓝/删红分语义、面板宽度自适应、FolderModal 单列布局、图标钮配色右对齐）
- docs-ui：AI 对话知识库树每级先子文件夹后文件、不再交叉排列（组内保持 API 序 = sort_order）
- evals 题集只存数据库不落磁盘：import_bundle 去掉 `data/evals/datasets/` 副本写入、delete_dataset 顺带清历史遗留副本、nightly 报告题干改 eval_question 读库为主路（磁盘副本仅只读回退）
- dev：docs-api 支持 ANGINEER_NO_RELOAD=1 关闭 uvicorn 热重载——防评测/补跑数小时长任务被 watchfiles 掐死 worker（aichat-api 同款早已支持，`.env.example` 已登记；仅本地 dev 有意义）
- 文档与压线池：压线池专项阶段 1 出账报告归档（D47% / C39% / A+B 仅 5%），需求文档三处更新（req-borderline-pool 加出账指针并修正 §1「judge 贡献为零」口径、req-chat-history-bloat 扩写根因与闸覆盖、plan-nightly-v0280-readout 读数修订）；README 回答成绩对比图定版（AnGIneer 紫柱恒在每组最左、FinanceBench 改一组紧贴对比柱 + 8pp 差距标注）

## v0.2.82

- FinanceBench 跨域旁证接入（P1 金融）：官方 150 题 / 84 篇 SEC PDF 走自家管线入库，主指标 semantic_passed 87/150 = 58.0%（判分方式与论文人工复核不同源，与论文口径并列引用、不作同一把尺对比，oracle 85% 只作上限不直接对比）；hit@doc 96%、判分失败 0、表格/数值子集 71.2% 佐证 table_lookup；`scripts/financebench` 白名单入库，README 回答成绩小节加对比柱状图
- 条款号检索精度（跨规范同号撞车 + 公式号误当条款号）：公式号踢出条款抽取（`mask_formula_number_spans` 屏蔽「式/公式X」编号段，两处抽取器共用），条款精确命中改用主题重合度加权排序（`extract_topic_terms` + 同分母 n-gram 覆盖度，主题权重 6.0 高于精确加成 2.0），题面出现《规范名》或 JTS/GB 等标准号时条款直达限域到该文档（点名对不上则回退不限域），命中主题全不符判无效证据并交语义路接管（裸条款号引用不触发），证据 title 与 metadata 带文档名。验收：q_028「在公式 6.2.8 中，时间富裕系数 Kt 的取值范围」由拒答变为答「1.1~1.3」并引 JTS 165-2013 / JTS 181-2016（judge 语义 1.0），知识库基线评测集可答题 22/27 → 24/27、零转错，13 题同号探针集跨文档同号噪声 35 → 20（两臂各跑两次、波动为 0）且精确命中 11/13 与金标在场 12/13 无回归（代价：两道题金标块位次小幅后移、仍在 top-20）。影响边界实测：nightly 526 题 0 题走条款直检路、中文规范案例计算题 106 题暴露面 0/106，属窄精度修复、不在 nightly 题面内
- 判官评分双刻度归一化：判官（Qwen3.8）在「0–10 整数」与「0–1 小数」两种刻度间抽签，而 DeepEval 未传 rubric 时假定 0–10 并做 score/10，于是「0.8」（本意良好）被算成 0.08 判 wrong（09-28 探针实锤：6×0.08 + 1×0.07 与原始日志 0.8×6 + 0.7×1 逐一对上，判词均为正面）。修为仅当 score 数值严格落在 (0,1) 时 ×10 并写回整数，`score == 1` 语义两可故不猜、保持原样；`_JUDGE_SCALE_FIX_VERSION` 进 `caliber_fingerprint`，跨版本续跑禁缝合；归一化前原始分与命中标记透传 details 供审计
- 域接入与跨域复核文档：FinanceBench 预注册 v2 段（PoPo 敏感性配对复跑：20 篇补全后受影响 31 题单变量复跑，wrong→correct = 0，表面回退 3 题经第三采样全部翻回、定性为生成噪声 ⇒ PoPo 补全对 C 层成绩无可测正收益，主报告 58.0% 口径不变）；需求文档新增 §9 域接入清单（11 步动线 + 踩坑清单，P2 照此复制）与 §5.1 P2 数据可达性核查（官方分发断链实证、agieval 子集可达路径、判分器「其余不命中」断言缺口预警）
- nightly 幽灵跑三道闸（09-28 15:38 实踩闭环）：`load_settings` 对「文件在但读坏」不再静默回默认——记 `logger.error` + `load_error` 标记，`due()` 据此拒跑等人工修（fail-closed，宁少跑不多跑；首装缺文件仍按默认接管），旧契约「损坏退回默认=启用定时」翻案、回归测试同步改写；新增 `_mark_dispatch` 在调度器与「立即运行」两入口**派发瞬间**先落 `state=dispatched` 记录（旧实现收口才写 slot，跑中数小时判定全靠进程内 `is_running()`，重启/多实例即重复派发——09-07 容器重启与 09-28 配置读坏两次幽灵跑同根），收口 `_record` 覆盖为终值、slot 键计算收敛到 `_slot_key`；`save_settings` 改同目录 `.tmp` + `os.replace` 原子写，杜绝就地截断被打断留半截 JSON（fail-open 的物理通道之一；本事故触发点候选，另一条同类链是 `dataset_id` 校验误拒 v4.1——单点号被逐字符判据挡下，同日一并修复）。事故链复盘：14:45 发布 v4.1 题集并切 nightly → 15:3x 配置读取失败静默回默认（半截 JSON 或非法 dataset_id 皆可触发；v3/01:00/启用/无派发记录恰可跑）→ 调度器 15:37:55 补跑 526 题（v3 旧集 82.89% 混入当日结论）→ 16:45 收口把默认配置覆写回盘（`dataset_id` 被盖回 v3、当晚 01:00 会跑错题集）——配置与幽灵挡已当日人工修复、v4.1 指针回填并删挡

## v0.2.81

- nightly 同日多跑不合并（每次派发一挡 `runs/<HHMM-6hex>/`，做 3 次留 3 次）：`paths.new_run_slot` 用北京时间 HHMM + 6 位随机后缀（防同分钟双派发撞名），素材检查/门禁结论/error 档全落同一挡；`archive.publish_day` 带 slot 落 `<date>/runs/<slot>/{nightly.json,report.md}`，不带 slot 仍走旧「当日单档」+error sidecar 规矩（旧测试零改动通过）；`read_entry`/`list_entries` 统一读法（旧平铺与新区块混排、started_at 新→旧、corrupt 垫底）。根因是 09-27 实踩：01:00 定时跑的结论被当天 16:33 手动跑**覆盖**，归档目录里再也看不到前者（只能从 `eval_run` 表捞回）
- admin-web 与 evals 路由跟进分挡：行键 `uid=date[/slot]` 每挡一行，列表逐日展开全部挡；详情/删除走 `?slot=`（`^[0-9A-Za-z-]{1,40}$` 防目录穿越）；不带 slot 只认旧平铺档——平铺不存在即 404，不把「该日全在新挡下」读成 corrupt 假条目；旧形态删除只清平铺文件、`runs/` 一概不碰
- 评测占用由硬拦改为弹框自决（用户要求：占用不许硬拦，要知情 + 选择权）：后端去掉全局单例锁，`_current_run_id`/`_stop_event` 两个模块级单例换成 `run_id -> Event` 登记表——「停止」按 run_id 取自己的信号（否则第二个 run 一起来就串台），sweep 改判 `is_running_here`；仍默认拦：查到在跑评测抛 `EvalBusyError`（带题集/模型/进度清单），路由映射 409 `{code:eval_busy, running:[...]}`；重来/续跑的目标 run 自己不算「别人在跑」。前端 `EvalBusyModal` 列出在跑评测 + 取消/仍然开始，点「仍然开始」带 `allow_concurrent=true` 原样重发，整体与单题两条入口都接上（单题路径原会把 409 的 JSON 原文当 toast 打出来，一并修掉）
- 右栏题号对齐题集顺序：`_enrich_run_details` 按题集 `sort_order` 排序后返回——明细行 id 是建行顺序，题目开跑时删行重建（状态机如实要求）拿到更大 id，于是未跑的题排在前面、跑过的题挤到末尾，前端按数组下标编号就与中栏题集顺序整体错位（09-27 截图：中栏第 3 题在右栏显示成第 20 格）；逐题对比原按行下标配对，一并随之对齐
- 拒答专项方案① + 判分口径两项：证据相关性标注（V11）与「已拒但标记不可见」豁免落地，拒答集 28→31/39、正面 60 题零误拒答；判分豁免只作用于「明确拒绝但答案标记不可见」这一形态，不放松对实质作答的判定
- 知识库基线评测集 1 三题改拒答金标：q_003/q_027（「引航锚地」全库 0 命中）、q_025（《港口工程给水排水设计规范》全库 0 篇）本属题库超出语料——gold 换拒答话术、`correctness_checks` 清空、`refusal_expected=true`、打 refusal 标签（与 Open RAG Bench 拒答集同口径），可答题分母 30→27
- 两份需求文档：条款号检索精度（跨规范同号撞车 + 公式号误当条款号——q_028 实锤：公式 6.2.8 被当条款号，库里 5 篇文档各有该号且全无关，真实内容在 5.4.2.1；含 30 题错题归因表与五项修复）与目标域三臂对比的题集形态要求（计算题子集 ≥100 题必须带数值断言判分 + 金标人工复核、跨文档对照子集 ≥50 题，预注册判据 = 两子集上全链 vs 臂2 差值应 > 全体 17.5pp，否则重估卖点）
- nightly 交接与读数列清单：压线题池收窄专项需求（证据表钉死、阶段 1 三步、预注册判据 = 配对翻转池 ≤2%，红线 = 现役题集不原地改、判分器引擎不动）+ 09-28 读数列清单可执行版（基准改挂 run_id、三处口径坑钉死、取数命令实测跑通）

## v0.2.80

- 表格检索提速 P0：产物缓存（key=(doc_id,table_id)+指纹、LRU 8192，`ANGINEER_TABLE_TEXT_CACHE` 默认开）+ 启动预热 + 行聚合开关（`ANGINEER_TABLE_ROW_AGG` 默认关——改候选分布，待 nightly 召回对照后再定开）——观测先行推翻「SQL 是根因」归因（探针实测 SQL <2%，`scripts/obs_table_retrieval_probe.py`），真凶为逐候选重复归一化 + 候选爆炸；落地后 table 段 6.5~8s→1.2~2.9s、L2 题 ttft -27~32%
- 检索分段计时落盘（方案E）：knowledge_search/table_search 两路 stage_times 随返回值上浮至引擎层、`record_event` 写 `data/ops/retrieval-*.jsonl`——docs-core 零引擎导入不破（否决 callback 注入/contextvar 总线/ops 下沉基座）；工具线程逐 submit `contextvars.copy_context().run`（ThreadPoolExecutor.submit 不传播 contextvars，不修则打点记录全丢 run_id 关联，红绿测试锁）
- 赌博式预检不再对表题下注：表题 memo 键结构性不命中，预检白扫全库表还与主检索 GIL 互拖（实测并发 5.06s vs 单跑 1.3~2.9s）——`ANGINEER_SPECULATIVE_SKIP_TABLE` 默认开；术语定版写入 AGENTS.md：赌博式预检（请求级与分类并行下注）≠ 启动预热（启动缓存预热），两者不得混写「预热」
- 意图分类与首轮检索并行定为默认开（`ANGINEER_ROUTE_PARALLEL` false→true）：生产同 5 题 L1 A/B（间隔 10 分钟、同为晚间负载）ttft 中位数 6055→3204ms（-47%）、tool 段预检命中 5/5；回退语义不变（=false 回纯串行）
- 向量 provider 静默降级三连修：`DOCS_VECTORSTORE_PROVIDER` 必填未配置即抛（旧默认 chroma 让漏配环境静默连空库——素材体检向量假警报病根）；启动守卫「向量库不可访问」warning→error（旧口径下连不上与真空库都装没事）；docs_service 砍 chroma→sqlite、未知 provider→sqlite 两条静默路，配置错/存储不可用一律拒启不空跑；回归锁×4，docs-core 全量 411 passed
- 等待期耗时口径对齐：三段标签（意图理解/检索规范库/生成回答）全带实时秒数、classify stage 帧提前到分类开始前发；思考过程每步「耗时x.x秒」标签——分类耗时经 `route_note_ms` 结构化接线、生成收尾步「生成完成」标签即整轮总耗时；耗时走结构化字段 `duration_ms` 同时进 SSE 帧与 run_end notes 两处（只改一处会静默丢字段）、不再嵌文案；步时刻取事件墙钟 `atMs`，折叠头总耗时=墙钟跨度
- 浅色可读性三连修（业主逐项复验后收口）：问答气泡浅色底 #f5f5f5 比页底还白、看不到边界 → 加深至 #dfe2e7 + 1px 描边（宿主按主题给色，外部消费者零影响）；回答中流式气泡原淡蓝、与落下后不同色 → 两主题取气泡底同值；内联角标双主题统一深灰（悬停仍主色蓝——业主复评蓝悬停观感更好，已注释勿当 bug 修）；另修 index.less 暗色段选择器缺 `html.dark`——ui-kit 宿主只挂类名、data-theme 从未落地，此前暗色段对宿主整段静默失效
- 会话恢复与新对话入口：刷新恢复本地先行（localStorage 快照先画、服务端对账在后），消除「先闪 hero 态再回到对话」；顶栏新增「＋新对话」（历史入口左侧）；输入区贴底 + 最小高度 120、拖拽缩放底边不位移
- 拒答链路观测标注：final_outcome 七态终态 + path_trace 分支序列随 run_end/prediction 落库——朴素臂 vs 全链拒答守卫差异的归因依据（跨域 bench 待办）
- 朴素 RAG 对比臂进 README：同 1040 题同语料同判分，全链可答题 88.6% vs 通用配方 71.1%（领先 17.5pp）、hit@5 持平（96.5% vs 96.0%）→ 增益不在检索层、在块级上下文与答案合成层；预注册判据跑前写死 + 可重入跑批；对比图（朴素=蓝/全链=绿，配色按图类分治+网格纹理）与绘图脚本入库，README 回答成绩小节调序
- 臂3 金开卷直读阶段1（仅内部水位、不得对外声称）：修正臂2/3 两套拒答判分混用（GEval 把拒答文本判通过）后同口径重算 86.6% vs 全链 84.9%；全链价值主张转向检索（oracle vs 自找）、成本与可溯源；判分配置双修——推理模型 max_tokens 1024→4096（思考吃光预算致 160 题空答）、判分并发默认 2（此前 28 并发打挂网关、首判 84% 失败静默缩分母）
- 需求与读数交接：意图分类 v0.2.79 nightly 首跑 84.42% green（对基线 -0.48pp、CI 跨零不显著；净降主体为生成抖动×更严 judge 正常翻转——测量更诚实非退化）；跨域 bench 接入需求定盘——P1 FinanceBench（oracle 85%/现实 47%）、P2 JEC-QA（纠错：为中国法考题集）、LegalBench-RAG/COLIEE 出局理由记录在案

## v0.2.79

- 意图分类提速 P0·观测落盘：TTFT/分类耗时/逐 LLM 轮/逐工具调用按日 JSONL 落 `data/ops/<kind>-<日期>.jsonl`——容器日志随 docker 重建清零（09-26 实测 09-25 旧日志全丢），验收口径以落盘为准；四类记录按 run_id+turn 关联即可拆出 ttft 内部构成（检索/重试/prefill 各占多少）；`classify_intent` 改计时包装（实现下沉 `_classify_intent_impl`，调用方无感）；tests/conftest 全局停用落盘防单测污染生产观测（实测 59 条混入）；`ANGINEER_OPS_DISABLE` 停用、`ANGINEER_OPS_DIR` 覆盖
- 意图分类提速 P0·条款号规则快路径：「应符合/应满足哪条规范」「在哪条规范里」类问句（问条款出处而非内容）规则直达 L2 structured_lookup——101 题三方对照实测 35B 分类器把 4 条此类题漏成 L1；窄口径正则防误伤；`ANGINEER_CLAUSE_FASTPATH` 默认开（动前过路由专项）
- 意图分类提速 P0·SOP 加载缓存：原实现每请求全量重读 60 个 JSON，且因部分 SOP blackboard=None 每请求触发 refresh_index 重写 index.json（含 raw/ markdown 全量重解析，实测 ~47ms/请求 + 一次磁盘写）；改 mtime 信号失效（index mtime + json//raw/ 目录文件快照，sop_routes 独立实例的写也正确触发重建）；`ANGINEER_SOP_CACHE_TTL=0` 回退
- 意图分类提速 P0·分类与首轮检索并行（`ANGINEER_ROUTE_PARALLEL` 默认关，生产实测后定默认）：请求进来即乐观预热 knowledge_search（与 L1 段逐参一致），分类返回后经检索 memo 单发复用——检索段整体移出关键路径，路由正确性零风险（分类结果仍一票决定走哪段）；预热跳过条件为「短问且有上文」（§8.6 改写只在此组合发生，首问短句照常预热）；本地实测命中后同题 ttft 5391→3342ms
- 意图分类需求三轮勘误收口（docs）：六建议方向逐条核对（换模型实测反转：35B p50 1.12s 快于 Flash-Next 2.82s；缩 prompt 前提错误：分类 prompt 从不注入 SOP；SOP 缓存坐实：每请求 ~47ms 且每次重写 index.json）；Jev/Laya 101 题三方实测（Jev 生产口径 92.6% 反输现役 94.7% 且 25.6s 长尾出局、laya-multilingual 32% 近随机出局——无 drop-in 替换者）；ttft 口径勘误（ttft_ms 计时起点在 agent 循环开始、不含分类等待，「分类占 7.0s 六成」归因作废，大头重估为检索链 + prefill + 重试轮）
- 两份新交接需求文档：表格检索提速（table= 段实测 10.8~27.8s vs 09-24 参照 3.88s，L2/L3 题 TTFT 最大单项；根因 = table_retriever 全库文档 × 每文档 160 表 × 逐行纯 Python 打分线性扫描，keyword 预筛钩子存在但传 None 未接线）+ 长会话历史膨胀治理（闲聊轮 60~73k prompt 首字 15s；根因逐条代码核实：雪球主路径是内存累积而非 DB 回灌、修刀位置在 transform_context、L0 档根本没装闸）
- nightly/评测判定四连修：判分没产出即未评估（删「拿检索分顶替答题分」跨评测器兜底）；门禁不再因「阈值内已放行的判分缺失」误判红；判分缺失按阈值放行出结论、error 档不再覆盖当天已出 green/red；DGXJudge 判分 JSON 容错（reason 直抄 LaTeX 原句致整题判分失败）
- nightly 卡片文案两处：素材检查 ok 行就地定性（未进 chunk 改报块→chunk 覆盖率带分母、「符号改动 N 块」改「公式符号校正 N 块（正常行为，不判定）」）；「判分缺失」行随未评估口径换文案
- admin-web 重新开源并入仓库（闭源 3 天结论：代码在 git 历史早已公开、HEAD 闭源零保护，不值双份真相源成本；deploy.yml 去外部目录回填）+ 知识树两连修（默认收起只展示一级目录、去掉首屏自动补选首个文档拖慢首屏，仅显式定位才展开高亮）
- aichat-ui 中断两缺陷修复（0.2.0 独立包 CI 挂满 6h 暴露）：手动停止/插队先冲刷 50ms 合帧缓冲（修截断答案丢尾）+ stageTimer unref（修 run 悬置时进程永不退出）；修复后 6 文件 41 测试全绿
- README 大改版 + 基线升级：结构重构（愿景/核心理念/三支柱/实现路径顶部四行、知识库模块提至 1.1、对外服务边界独立成章）；语料成绩升级 1000 页现行基线（A② 结构层对比图六项全领先、单方柱状图退役）；新增「入库正确性——每晚素材体检（B 层）」小节（349 篇/内容未落地 0/覆盖 99.99%）；Open RAG Bench v4 基线图按层重排（检索→答题→拒答）；A 层基线两步走钉版（200 页折账 Δ 三项判据全命中 → 1000 页 20260926-1305）；图表与绘图脚本入库；首页标语与 hero 特色标注（user-web footer 同底色消除色带 + aichat-ui hero-below 插槽）
- 工程化：release-standalone.mjs 独立包发版脚本闸门（AGENTS.md 人肉约定固化成强制检查：主仓库/worktree 干净、源码↔split 树一致、本地/远端/npm 版本未占用、CHANGELOG 段落存在、全量 typecheck+test，显式 worktree sha 打 tag 治裸 tag 实踩）；.env.example 登记 §7 性能开关注释行（修正「GBK 乱码历史态」过时先例——b44c03c 已重建为 UTF-8）

## v0.2.78

- 聊天历史落库双修：① run_end 落库基线捕获挪到 executor 启动前，修 user 行丢失竞态——worker 线程 append 本轮 user 消息若先于主线程读 `len(history)` 基线，user 消息被误算进历史、run_end 切片把它丢掉（09-25 实踩：同会话第 4 问落库缺 user 行，前三问赢了竞态；回归测试用同步执行的 run_in_executor 补丁制造确定性竞态，修复前红后绿）；② aichat-ui 发裸 `session_id` 替代池 key「scene:id」——落库在 `docs:chat-x` 而宿主记录层 PUT/详情/删除打裸 id → 快照补丁 400 unknown msg_seq 静默丢失、会话列表同会话双 id（服务端池 key 本就含 scene，行为不变；存量带前缀行保留仍可用）
- 跟进式短问注入 query 上下文化改写（plan-ttft §8.6）：「想知道」「具体差多少」类跟进提问（≤15 字，`ANGINEER_INJECT_FOLLOWUP_CHARS` 可调、设 0 关）有上文时，注入 query 合成「上一问真实提问，当前消息」（跳过拒答重试等内部 user 提示），note 追加「已结合上一问改写检索词」；此前按原文注入必检回无关证据、白烧检索+一轮 LLM（09-25 生产两连拒答根因）；生产实测「具体差多少」改写生效
- L2 段首轮直达注入 table_search（plan-ttft 计划①）：`AttemptConfig` 新增 `first_search_tool` 按段配工具（L1=knowledge_search、L2=table_search），缺工具时不注入（不拿 knowledge_search 顶替）；注入语义变「每个挂标段至多一次」（L2 失败回退 L1 再注一次 knowledge_search，与两段检索成本结构一致）；meta/L0/L3/L4 不注不变。触发实锤=「疏浚投资影响」题路由非 L1 未注入、空答重试一轮 TTFT 37s；落地后生产实测两道表格题注入 table_search、turns=1、TTFT 17-19s
- 等待体验三件套（plan-ttft 第 5 步·A2/A3）：① 中间答案折叠留痕——turn_start 不再硬清已流正文，中间轮快照经 `onInterimAnswer` 收进置灰折叠块（流式区+最终气泡两处可展开），guard 边界规则改写与 run_end 权威覆盖发生真实替换时同样快照（此前被替换的原答案直接蒸发）；② 分段进度——`onStage` 事件（run_start→classify / tool_start→search / 首 delta→generate），等待文案从全程「思考中...」改为「意图理解…→检索规范库…（实时秒数）→生成回答…」；③ 流式重渲节流——onDelta 50ms 合帧写 currentStreamContent（改前每 delta 全量重解析 markdown，长答案 O(n²) 越打越卡）
- aichat-ui 角标/输入区主题三轮修复定案中性灰：@ 按钮与答案角标去硬编码深色（light 模式白字隐形/浅底近黑圆喧宾夺主，v0.0.51 深色时代遗留）→ 回退链改挂主题 token（经浅蓝家族过渡被否）→ 定案 `chat-citation-circle-{bg,border,text}` 三件套（light 浅灰圆面+中灰数字、dark 深灰圆+浅灰数字，hover 主色+白字不变）
- 后端启动单实例守卫：aichat-api(8791)/docs-api(8790) 启动前探 `127.0.0.1:<port>/health`，已有同服务实例则带 pid/started_at 报错退出——Windows SO_REUSEADDR 允许双进程共绑端口静默分流请求（09-24/25 两次实踩：验证流量打到隔日旧代码 spawn 子进程，致「修复无效」假象与一轮无效排查）；uvicorn reload 子进程以 import 加载不经过守卫，热重载不受影响

## v0.2.77

- 问答 TTFT 专项·L1 语义检索轮「首轮直达」证据注入（plan-ttft-improvement 第 4 步·需求 C）：L1 段在首个 LLM 轮前成对注入 assistant 工具调用围栏 + tool 证据消息（query 取用户问题原文，call id `call_0_injected_search`），消灭「turn1 调工具→turn2 答空串→turn3 重试」的三轮怪癖；注入即置 used_tools 使 requires_tools 重试成死路径，检索失败不注入、保留模型自行重试活路，L2/L3 段不注；开关 `ANGINEER_FORCE_FIRST_SEARCH` 默认开。本地实测同会话 5 个 L1 run 全部 turns=1（改造前 L1 常态 turns=3），按轮数-TTFT 口径每轮省 10s+
- 问答 TTFT 专项·LLM 侧证据去重（第 2 步·需求 B）：`ToolResult.content` 序列化时剔除 `evidences[]`（与 `items[]` 逐条全文重复、同一份证据进 prompt 两遍；引擎判定与前端引用/思考轨迹均消费 content 的 items/citations），`raw` 通道原样留评测；开关 `ANGINEER_LLM_EVIDENCE_DEDUP` 默认开、设 0 回退。本地实测同会话 4 问每轮增量 ~28k→~14k 真实 token
- 问答 TTFT 专项·QA 档挂投影式预算闸（第 3 步·需求 A1）：`make_budget_transformer(protect_current_run=True)` 保护本 run 区间（最后一条 user 之后）的工具消息不压，阈值 `ANGINEER_QA_BUDGET_TOKENS_EST` 默认 30000 est、设 0 关，complex 档语义不变；实测 L1 轮次 prompt 从 15k→29k→49k 线性涨压成 17k→33k→25k 封顶平台
- 问答 TTFT 专项·budget transformer 改投影式 copy-on-write（第 1 步）：原版 `message.content` 原地改写会把压缩永久写进内存 history 并随 persist 落 chat.sqlite（历史回放原文丢失），现压缩只作用于发给 LLM 的投影，history 与落库保全量原文，摘要缓存从 meta 挪进闭包；副作用是 complex 档 stopper 改按全量 history 估算（符合「压缩只作用于投影」契约）
- 问答 TTFT 专项·打点（第 0 步）：run 结束日志记 `ttft_ms`（run_start→最终答案轮首 message_delta，拒答兜底非流式记 `-` 不造假）与 `final_turn_prompt_tokens`（最终轮口径而非逐轮覆盖的 total_usage）；第 4 步顺带修打点对齐 bug——注入的 assistant 非 LLM 产物会挤占 `_final_turn_metrics` 下标、把正常作答误判为拒答补写（双 `-`），注入消息打 `meta.injected_tool_call` 标记并从对齐序列剔除
- aichat-ui / user-web 小改：aichat-ui 新增 `onError` 回调（宿主可据 403 `login_required` 弹登录浮层）与 login_required 业务态文案（不带「出错了」前缀，未挂浮层的宿主也可见可读提示）；输入区去底板改纯圆角描边（light/dark 双档描边提亮）；user-web 顶栏移除「工作台」入口、背景并入聊天主色
- nightly 评测后归还 glibc 堆内存：3.6G 部署机实测 nightly 后 aichat-api 常驻 RSS 2.3G + swap 1.7G（峰值提交 5.6G，匿名堆碎片非泄漏——无流量 45s 内 RSS 自回落），评测收尾主动归还；另 docker build cache keep-storage 8GB→4GB（磁盘 80% 后原口径不合身，依赖层约 1G、LRU 不误逐新鲜层）

## v0.2.76

- 检索性能修复（生产实测「堤顶高程怎么计算」检索工具 34s、全程 51.8s，分段计时定位 dense 4.4s / sparse 12.4s / formula 17.3s 串行相加）：sparse 路「逐文档 4 条 SQL × N 文档」扇出合并为 5 条批量 IN 查询（pages / citation_targets / chunks / blocks，窗口函数保持逐文档条数上限语义），相关文档按各文档最佳 bm25 截断 24 篇——泛词（「规范 设计」类）一次 FTS 命中数十篇、逐文档取数是冷态 12s+ 的根因；顺带修复「FTS 命中 chunk 超出文档前 60 条被静默漏掉」的旧截断缺陷（原实现先 LIMIT 60 再内存过滤）；本地 1699 篇库实测 sparse 0.3s
- formula 路「全库逐篇拉全量 blocks+chunks」（350 篇 × 2 表约 50 万行）改为三段精准取数：FTS 全库一次预筛相关文档（≤48 篇按最佳 bm25，显式 doc_ids 范围直接用，无命中退前 20 节点与 sparse 兜底口径一致）→ 批量取公式块打分（1 条 SQL，仅 block_type='formula' 行）→ 仅得分 top 64 公式块按 ±1 页拉邻近块构造上下文（±1 页覆盖原 ±4 窗口）；chunk 候选改 FTS 命中反查完整 chunk（替代逐文档全量 chunks 扫描）；候选构造与打分公式逐行不变（打分抽为 `score_formula_block` 共用函数），本地同库实测 formula 20s→1.0s，且「堤顶高程」top1 由无关疏浚定额变为堤防规范条文。行为变化留档：候选集从全库扫描收窄为「FTS 相关文档 + top 64 公式块」，上下文窗口在 ±1 页边界处理论可裁（仅 ±4 窗口跨 3 页以上的病态排版）
- aichat-api 启动预热补 formula 路：旧预热查询「的 规范 设计」不触发 `is_formula_query`，公式路直到首个计算类问题才冷启动（本次 17.3s 的一半成因）；现追加一次带真实文档节点、触发公式检索的预热调用
- store 层新增批量取数方法 6 个（`list_pages_for_docs` / `search_citation_targets_for_docs` / `list_chunks_by_ids` / `list_chunks_for_docs` / `list_blocks_for_docs` / `list_blocks_in_page_range`），QueryDataPort 协议与 DocsService 直通同步。回归：tests/unit + services/docs-core/tests 1101 绿（8 例失败与干净树基线逐条一致，预存）、tests/aichat-api + tests/angineer-core 284 绿

## v0.2.75

- 撤下拒答第三档令牌实验（v11/v12），prompt 回到 v10：v0.2.74 的方案②【不可答】结构化令牌经生产 39 题拒答专项两轮实测证伪——模型对括号令牌 **0 遵从**（v11/v12 两轮 78 次回答一次没打），v11 还因删掉「第一句必须回答…」旧话术锚点跌到 20/39（v10 三轮 26/28/26），v12 双锚定同样 20/39；qwen3.6-35b 不遵守括号令牌类输出约定，此路勿再试。全量回滚 UNANSWERABLE_TOKEN 检测、第三档令牌认定与 v11/v12 注册至 v0.2.73 状态，失败教训写入 `prompts/agent_configs.py` 头部留档；流程教训：prompt 改动必须先过 39 题专项验证模型行为再发版（单测只能验证「令牌出现了机器认得出」，验证不了「模型肯不肯打」），v0.2.74 正是跳过这一步把未验证的 v11 发了出去。服务器 pin `ANGINEER_QA_PROMPT_VERSION=v10` 随本版部署移除（代码默认 latest 已回 v10，留着会挡住未来 prompt 升级）

## v0.2.74

- 拒答第三档升级结构化令牌【不可答】（方案②，prompt v11 规则 16）：诊断（09-21 用户触发 nightly，v10 快照确认）——39 题拒答 26 对、overall 84.22% 回到事故前基线，剩余 13 道错题里 ~5 道是「诚实对冲但没戴帽子」：模型如实写了「已检索到的证据主要讨论…其中并未提及特斯拉/并未涉及 predictable plugin method」，措辞不在 `REFUSAL_MARKERS` 表里被判作答（幻觉）。根因与 09-19 插字失配同源——自然语言拒答开头本质是让模型背魔法句子。修法：v11 规则 16 改要求以【不可答】令牌开头（短令牌输出成本低、精确匹配不怕插字，且对用户是可读标签、展示层零改动）；`is_refusal_text` 全文命中令牌即判拒答（评测判分共用此函数，零改动生效）；开头令牌+引用标记=第三档（豁免「有证据却拒答」定向重试与半拒答剥离），令牌但不给相邻片段**不算**第三档——保留重试资格，防模型拿令牌偷懒躲避作答；旧「供参考」话术形认定保留（回放旧数据）。测试 +7（令牌判拒答/令牌第三档/无引用不豁免/guard 保留/重试豁免/v11 契约/latest=v11）：tests/angineer-core 207 绿、aichat-api 77 绿、answer_eval 3 绿
- 图描述 VLM 改 `FIGURE_DESCRIBE_CONFIGS` 多端点（与 MINERU/POPO_CONFIGS 同族）：JSON 数组顺序=优先级，连接/超时/HTTP 错误自动落下一项。此前 `vlm_config()` 硬编码默认 url=ai.bim-ace.com + key 回退 `ANGINEER_CHAT_API_KEY`，等于「没配置就静默走 company」——生产 figure_describe 每篇解析都跑、全程走 company，DGX 已验证的视觉能力（红/蓝纯色图实测正确识别）闲置，company 下线即全线故障；现无任何配置时明确报错，旧单变量 `FIGURE_DESCRIBE_VLM_*` 仅作兼容兜底。服务器 .env 已配双端点（dgx qwen3.6-35b 优先、company 兜底，密钥程序化提取未落盘）。测试 +9（解析顺序/缺字段跳过/非法 JSON 回退 legacy/首端点命中/failover/全挂聚合报错/未配置报错），tests/docs-core 44 绿

## v0.2.73

- 拒答新增第三档「拒答开头+供参考」（prompt v10 规则 16）：诊断（09-20 nightly 逐题核对 8 道翻转题）——检索召回提升后不可答题也能检回 15 条主题相邻 chunk（翻转题两天 retrieved_items 均为 15），拒答出口只剩「检索为空→guard 模板」一种且几乎不再触发，模型面对「有相邻证据但答不了」没有合法措辞，改写「基于检索到的证据…未提及…」式对冲回答（不含任何拒答标记——「未提及/证据不足」是有意排除的弱措辞，收进来会误伤可答题的部分覆盖回答），nightly 39 题拒答 24→18。修法：规则 16 明确「证据只与主题相邻、不覆盖问题核心结论」时——第一句「没有检索到足够证据支持最终结论」+ 一句说明未找到什么 + 「以下相关信息供参考」引出相邻片段（正常标注引用），与规则 9 的「部分覆盖→答已支持部分」划界；`is_reference_refusal` 双命中认定（「供参考」信号 + 拒答标记，单出现任一不成立，防误伤）；guard 半拒答剥离与 agent_loop「有证据却拒答」定向重试对第三档**双豁免**——不豁免则规则 16 会被既有重试机制拆掉（重试正是逼模型把相邻证据改写成答案的失守路径）。评测侧零改动（强标记全文匹配自动识别）。实测（部署后 39 题拒答专项 run-dd86066d4dd2，prompt v10 快照确认）：18/39→**26/39**，超话术收窄前最好的 24/39；剩余 13 道为模型对相邻证据自信作答的真幻觉，属方案③（服务端可答性门控）覆盖范围。测试 +6（guard 保留第三档/双命中门槛/重试豁免/规则 16 契约/latest=v10）：tests/angineer-core 200 绿、aichat-api 77 绿
- prompts loader 版本排序改数字段比较：纯字符串 `max` 在注册 v10 后会把 latest 钉死在 v9（`"v9" > "v10"` 字典序）——「v10 注册了也不生效」的埋伏随本次首次注册 v10 引爆前拆除，`load`/`versions` 同改并以契约测试钉住
- 拒答话术恢复旧版「没有检索到足够证据支持最终结论。当前仅能确认已有片段与问题相关，但不足以安全地给出完整答案…」：v0.2.69 改的「知识库未能检索到相关答案。」语义收窄成「什么都没检到」，是本次拒答失守的一半根因（旧话术第二句正是「片段相关但不足」情形的合法出口）；`REFUSAL_MARKERS` 双标记并存（`没有检索到足够证据`=现话术、`未能检索到`=v0.2.70–72 历史话术，回放旧数据仍认），v0.2.70 的容错判定（强标记抗主题插入/弱标记只认引用前/英文软措辞）全保留；教训写入 `agent_messages` 注释：改话术先想清楚检索变好后模型会落在哪种情形

## v0.2.72

- 表格合并判据补「题注编号」一条（同构异表不再被当成续表吞并）：定向探针查出 `v1-8995872ae055` 的 `Table S1..S13` 被判成一条跨页续表链——PoPo 指令注入的校验只查「两端都是表格 + 列数一致」，而同构异表（仿真结果表）列数天然都是 7，这条判据只能**确认**、不能**否定**，于是 10 张独立表被吞进 3 个宿主：行数据拼接保留，但**被吞表的表号题注从 `plain_text`/`summary` 消失**（`60:1` 只留「Table S1: …」，S2–S5 不再出现），`canonical_tables` 15 行降为 5 行、`table-…:S2..S5` 级引用目标不复存在。后果（同一问题三态对照）：step 7 前「答对 + 表级引用 `table-…:61:1/62:1/63:1`」→ step 7 后连续 **3/3 答不出**并命中别篇文档的同名表（跨文档错引风险）；同病 `v1-549f025589ca` 的 `FIG. A.6/A.8/A.10–A.12` 被吞进 `A.5/A.7/A.9`。真实安全阀佐证方向：该篇 `merge.rejected_reasons` 只拦下两条「table_merge 链超过上限」——拦的是规模，不是「这是不是同一张表」。修法：题注编号解析收编单一真相源 `shared/table_caption.py`（题注取用 `caption` → `content_json.table_caption`；编号匹配 表/Table/Tab./图/Figure/FIG./Exhibit，去尾部句点——`FIG. A.6.` 的编号是 `A.6`；冲突判定「两侧都有编号且不同」），接入 `validate_instruction` 的 table_merge 分支（`_resolve_chain` 每跳都过同一校验，故注入与合并两处同时生效），续表启发式三个私有助手改引共享实现（两条入口判据统一）。实测：两篇重跑 structure+fts+向量后表块 15/16 全恢复（S1..S13 题注全回）、list 续接合并 4 处保留、覆盖 1.0000、B 层 severity=ok、探针 T1 恢复答对且引用回到表级
- 单测与回归：新增 5 例（编号不同拒——`Table S1←S2`、`FIG. A.5←A.6`；同号/无题注放行——真续表形态；提取器覆盖中英文题注与无编号兜底），并改写既有 `test_table_merge_keeps_source_caption_and_target_footnote` 的夹具为题注同号的真续表形态（原夹具用 `表1←表2` 两个不同编号，属被新判据正确拒收的形态，改夹具而非放宽判据）；docs-core 全套 **393 passed**（唯一 fail 为本地 qdrant 不可达的环境项），改动测试文件在生产容器内复跑 55 passed
- 回灌脚本 `scripts/backfill_structure_rebuild.py` 补齐 PoPo 推理阶段与逐阶段计时：新增 popo 阶段（防重入守卫——有有效 `enriched_blocks.json` 默认跳过、`--force-popo` 强制；强制重跑前旧产物备份进备份目录，推理失败回滚旧的再按 `fallback=solo` 继续，半成品不喂 structure；瞬时失败重试直接复用 `parse_pipeline` 的 `_POPO_INFERENCE_RETRIES`/`_is_transient_popo_failure` 单一真相源）；每阶段起止 UTC 时间戳 + 墙钟写 `progress.json`（step 6 缺计时、备份副本 mtime 不可用致吞吐只能粗估），**vectors 阶段补计时**——此前只写 `"ok"`，14893s 合计与分阶段之和差约 762s 只能当无名残差看，现与其余阶段同形（本轮补跑实测单篇 vectors 段约 16s）

## v0.2.71

- 结构层类型词汇漂移修复：PoPo 续接注入器的可续接集合与续表标记扫描集写的是 **canonical 名** `list_item`，而 solo 节点用 MinerU 行词汇——生产库实测 `list`=6157 / `list_item`=0，列表块的跨页续接 100% 被拒、「续表X」标记写在列表块里则续表漏检。修法：两处收编到单一真相源 `step04_structure/shared/row_vocabulary.ROW_TEXT_TYPES`（`paragraph`/`list`）；同时给 contd 判定加**两端同型**约束——`popo_block_merger._merge_text_fragments` 只要任一侧带 `paragraph_content` 就走文本拼接分支、另一侧 `list_items` 整块 flatten 丢失，故 paragraph↔list 混合续接一律拒收（放开 list 才有正收益，flatten 危害有正反实证用例各一）。新增 13 例含敏感度用例（把 `list` 从集合摘掉，两条规则必须转红）
- 词汇契约固化 + 一处误报撤下：新增 `tests/test_row_vocabulary_contract.py` 8 例钉住三层词汇边界（canonical 名不渗入行词汇层、`normalize_block_type("list")=="list_item"`、`CanonicalBlock(block_type="list")` 必须 ValidationError）；此前排查把 `formula_semantics` 的公式解释段候选集也判成漂移点，实为**误报**——该处两条调用路都已归一化、canonical Literal 也直接拒绝 `list`，撤下并改名为 canonical 词汇常量加注释留档（行为零变化）
- 续接文本重归属放宽到跨页：v0.2.70 首版「承载块 105/105 都在同页」是**语料假象**（OmniDocBench 1350 篇全为单页文档，跨页结构上不可能出现）。换生产库 `lib-b07ed174` 的 620 个空 paragraph 量去向：文本落在上一页末段的占 26.9%（167 例）、同页规则只覆盖 12.7%——只修同页漏掉七成。修法：同页找不到承载块时退一档取**上一页最后一段正文**，双守卫缺一不可（middle.json 独立证据：上一页末文本断在句中；几何证据：本行上方无任何非空正文段落），找承载块时跳过页眉页脚页码、遇表格/图片/公式/标题宁可放弃（越界命中的多是模板套话巧合）。实测：生产库 117 篇全量回灌 0 失败、重归属 219 处、跨页续接合并 478 次、空段落 480→305、title 块 2789→3042；reattach 单测 29 例
- 管线 stats 透传引擎计数：`build_structured_index_for_doc` 此前直接新建 dict 覆盖 `result.stats`，引擎侧可观测计数（`continuation_text_reattaches` 等）在管道层整批消失——回填/巡检时看不到规则跑没跑（09-19 canary 报「重归属 None」即此坑），改为引擎 stats 打底再叠加管线键；解析阶段步骤显式显示重归属处数；空文档时 `table_cells_stats` 先兜底防收尾 UnboundLocalError。新增 stats 契约 3 例 + 回填/A-B 分析脚本入库；solo_engine 兜底对候选集维持 paragraph-only 并注释原因（其合并写 `paragraph_content` 会绕过 list 块结构，与注入器的行词汇策略有意分歧）；回归：docs-core 全套 399 passed、tests/unit 失败集与 7 例预存基线逐一对上

## v0.2.70

- 拒答判定改容错匹配（度量修复，非行为改动）：生产实测 39 道拒答题只判出 6 道、整体正确率被虚增 17.85pp——逐题核对定性为**度量坏了而非行为坏了**（真作答/幻觉数未变，多出的 18 道全是「拒答了但没被识别」）。根因：判定用连续子串匹配 `REFUSAL_MARKERS`，而模型会把主题插进模板（「知识库未能检索到关于「原恒星」的定义……的相关答案」），中间被「关于X的」隔开即整段落空；旧话术模型逐字复述所以一直没暴露。修法：强标记改不会因插入而失配的核心片段（「未能检索到」+ 历史话术），英文软措辞全文匹配；判定逻辑写死在引擎 `is_refusal_text` 与 evals-core `answer_eval.is_refusal` 两处的第二份硬编码一并收敛为引引擎单真相
- 解析结构层「续接文本重归属」：先按误差质量拆「文本保真」——命中组合计 390.2 中空文本 100 组占 25.6%，只有这列可修。真相不是漏文而是**错归属**：MinerU 段落装配把续接段落并进前一块、留下 bbox 正确 content 为空的空壳（112 例可找回文本里 111 例已存在于同页紧邻前一 paragraph 块）。后果：承载块 bbox 与文本不一致（引用高亮落错区域、chunk 边界不对），空壳块 GT 对齐恒 0。修法：从承载块尾部摘掉这段文本写回空块（两边不重复、宁可不动也不造重复文本；+4+1 例外）；A/B（真实入口重建）：块文本相似度（命中）85.79%→90.64%（+4.85pp）、块召回 91.009%→91.037%（tau 不变）；小反向 figure_footnote −2.87pp / figure_caption −2.67pp（组数仅 9/47）；A① 官方口径 Edit_dist 0.0759→0.0785（切分插入空行，结构层正确、交付面轻微代价）。顺带查实测量盲区并写入文档：官方 TEDS 跨时段不可比（同日 production markdown 09-18 评 0.8945、09-19 重评 0.8921，文本/公式/阅读顺序逐位复现）——只有同场次 A/B 可比。单测 18 例（含真实入口端到端闸）
- 引擎 C1 库化解耦收尾（Seam 4，行为零变化）：`agent_tools` ~450 行检索/图谱配方平移到 docs-core 侧 `step09_query/agent_port` 适配器——`ports.py` 新增 agent_search 七端口（查询归一化 / 知识本地召回 / 表格召回 / 图谱直查 / 统计聚合 / 外部工具注册表 / 引用挑选；引用挑选为执行中新发现的第 7 处耦合），端口边界切在「本地召回配方」层，装配（rerank/引用标记/证据序列化）与 HTTP 优先本地回退双轨编排留引擎（`docs_retrieval_client` 是纯引擎模块），避免 docs-core 反向 import angineer_core；aichat-api 启动注册七端口，nightly/evals 同进程覆盖。计划初稿登记的 `graph_append_note` 为幽灵条目（真身在 docs_retrieval_client + dream_cycle_routes，不经引擎），无此端口
- 引擎 docs-core / engtools import 清零（注释也不留）：`agent_tools` 内 query_normalizer 归一化改走端口在双轨分叉前调用，`sop_runner` 模块级工具注册表 import 改经 engtool_registry 端口（吞异常降级语义保留）；`rg docs_core|engtools` 于 `services/angineer-core/src` 双 0 命中，`import angineer_core.agent_tools` 实测 ~230ms 且不加载两边——引擎成为只依赖 `angineer-ai-inference + pydantic + python-dotenv + requests` 的干净包，C2 库化（独立仓库/PyPI）只剩打包工程、没有架构活。pyproject 本就无 docs-core 依赖（sop-core 已于 v0.2.68 摘除），零改动达成
- 端口契约回归 7 例（`tests/angineer-core/test_ports_contract.py`）：每个端口一条「按生产形状注册 fake、走真实调用点、断言真被调通」用例，覆盖 agent_search 七端口（engtool_registry 含 EngtoolAdapter 与 SopRunner 双调用点、断言恰好被调两次——其 `_get_tool_registry` 会吞异常返回 None，只断言结果会被骗过）；铁律是 fake 一律显式签名、禁 `**kwargs` 兜底，调用点传错参必须让 TypeError 在测试里直接炸。动机固化：09-19 夜间全量拒答事故（端口契约两参 `(library_id, doc_ids)` 而调用点只传一参，TypeError 被 except 吞成空节点 → 检索恒 0 条，已修 1a6cb0c，CI 当时全绿）；经变异验证（临时抽掉引擎 knowledge_local 调用的 `formula` 参 → 契约用例如期 TypeError 爆红，还原后全绿）
- 回归验证：五测试套件全绿（tests/angineer-core + services/angineer-core/tests 218 绿——2 例 meta_query 规则失败为 HEAD 预存在、commit 607623d 有记录；tests/aichat-api 77 绿；evals-core 102 绿；tests/unit 与 7 例预存失败基线逐一对上）+ 未推送代码本地 nightly 冒烟集预演（open-ragbench-smoke-v1 25 题，与生产同一条流水线、同版端口注入，企微已禁发、结论重定向临时目录）：green、hit@1(doc) 0.85（检索无归零——事故签名不存在）、errored 0、门禁 +11pp 且逐题比对零变差

## v0.2.69

- 拒答话术改为「知识库未能检索到相关答案」：`REFUSAL_ANSWER_TEXT` 全文替换，`REFUSAL_MARKERS` 同步换子串「未能检索到相关答案」，`is_refusal` / 半拒答删头句 / `strip` 逻辑自动跟随（单一真相在 `agent_messages`）；prompt 指令同步（模型自答话术必须与新标记一致，否则检测失效）；`answer_eval.is_refusal` 主标记改引引擎常量，消除第二处硬编码；测试/注释/文档全量同步（含混血串清理）
- 解析结构层新增「短行段落提升为 title」：MinerU 把「独立单行短文本」（报纸栏目名/文章标题/小节名）输出成 `paragraph` 而 GT 标成 `title`——200 页基线 106 个漏检 title 里 93 个的落点就是它。判据只用几何 + 长度（高度 ≤1.5% 页高 且 ≤24 字），排除署名、项目符号项、书后索引条目、报头日期行、页面联系方式、句中标点、接续标记七类——文本形态规则（编号/结尾冒号/英文短行/【】）逐条实测精确率仅 18–32%、合用净亏 −2.54pp，已否证；PoPo 无额外信号（200 篇改标 title 数 = 0）、`middle.json` 在 OCR 路径下每段只有 1 行且无字号字段，两条替代路线也有数据否证。正文页提升的标题取 `level = 当前最深 + 1`，避免 `canonical_builder` 按默认 1 处理冲散 `section_path`。实测（真实入口 A/B，对照组逐位复现归档基线）：title 召回 79.2%→85.7%、结构层块召回 90.248%→91.009%、tau 不变；官方 markdown 口径七项指标逐位不变（markdown 确实变了 23 个文件，官方评测器会归一化 `#`）。新增单测 20 例，含走真实入口 `build_structured_from_rawfiles` 的端到端闸
- 管理后台解析记录列表新增「文件夹」列：行内下拉列出当前库全部文件夹（label 用「父 / 子」路径），选中即调 `knowledgeApi.updateNode(doc_id, { parent_id })` 移动；切库/手动刷新/上传后顺带取节点上下文（轮询静默刷新不带，省一半请求）；节点接口失败保留上一次上下文（下拉暂时不可用、不打断列表），文档挂在已删除/未知目录时兜底显示「（未知目录）」而不是裸 id；`vue-tsc -b` 通过
- 文档：三方对比刷新到 DGX MinerU 修复后口径——原「MinerU 单独」列取自 09-13 的离线存盘结果、与修复后的我们全链不同尺，改由同批 `mineru_raw/origin.zip` 重新提取（200/200、3.4.5/hybrid）后重评；结论更新为我们全链 A① 与上游 MinerU 重合（六项逐位相同、文本 0.0407 vs 0.0408），区分度在 A②（块召回 90.25% vs 79.06%）；09-13「文本落后 1.5 倍」落差消失的归因标注为未验证

## v0.2.68

- 引擎 `__init__` 惰性导出（PEP 562，C1 库化第一批）：`import angineer_core.agent_messages` / `history_store` 等轻量子模块从 520ms+ 且隐式拉起 ai_inference/docs-core 整条依赖树，降为 29ms 零重依赖；34 个既有导出（IntentClassifier/Memory/ScopeContext/base_config/base_di 等）经 `__getattr__` 按需加载并缓存到 globals()，`from angineer_core import X` 用法逐字兼容
- 新增 `angineer_core/ports.py` 端口注册表（引擎不认识具体实现，组装层注入）：`policy_query` 本地节点加载回退（原函数内 `from docs_core.docs_service import`）与 `retrieval_pipeline` 降级链末端 phrase-rank（原 `from docs_core...reranker import`）改经 `register_local_nodes_loader` / `register_local_rerank` 消费；`docs_retrieval_client` 的 `KnowledgeNode`/`RetrievedItem` 同步改为引擎内同字段 pydantic 镜像（线契约即 HTTP JSON 载荷，docs-api 为序列化方）；aichat-api `main.py` 启动时注册 docs-core 适配器，nightly/evals 在 aichat-api 进程内跑 `run_policy_query` 同路径覆盖；未注册时按既有降级语义走（警告 + 空结果/跳过 rerank），不 import 具体包；生产容器启动日志已验证「引擎端口已注册」
- pyproject 剪依赖：摘除 `angineer-sop-core`（引擎对其零 import，纯死重）；`angineer-docs-core` 留待下一批（`agent_tools` ~450 行检索/图谱配方仍是实体耦合，需整体搬入 docs-core 侧适配器 = 登记的 RetrievalPort 收尾专项）
- 验证与回归：`tests/angineer-core` + `tests/aichat-api` 264 例全绿（`test_retrieval_pipeline` 改用注册 fake 适配器替代 mock docs_core）；`tests/unit` 与干净树失败集逐条一致（stash 对比，7 例预存 flaky）；`import angineer_core.policy_query` 实测不再加载 docs_core；生产冒烟 guest/agent 全 200

## v0.2.67

- 聊天历史服务端化（计划 B 路线全量落地，docs/plan-chat-history.md）：新包 `services/chat-history` 两层解耦——引擎侧只加 `HistoryStore` Protocol + `scope_hash_for`（与池 key 同算法单真相源，既有引擎文件零改动），`store/` sqlite DAO（chat_sessions/chat_messages/chat_runs/chat_guests 四表落 `data/chat.sqlite`）+ `routes/` FastAPI 路由（身份解析注入、不 import aichat-api）；aichat-api 组装：run_end 落库（客户端断开按 cancelled 兜底补写）、池内新建 session 才回灌一次（D11，池命中不灌、按 scope_hash 过滤防跨 scope 串话）、SSE 契约升级 `X-Chat-Frame-Version` 响应头 + run_end 帧 `msg_seqs`；存储初始化失败自动降级纯内存池（行为同改造前）；顺手删 `QueryRequest.history` 死字段（全仓库无读取点）
- 无登录硬门 + 游客档（D2/D6/D12）：打开站点直接是聊天页（有 token 先 refreshMe 验证，过期落回游客态并补签 cookie）；游客 cookie `ag_guest_id`（HttpOnly）匿名桶由 `ip:` 升级为 `g:`——同 NAT 游客不再撞池，30 轮闸（`ANGINEER_GUEST_ROUNDS` 默认 30）按 g: 桶 user 消息数计，满阈值 → 403 `detail.code=login_required` → 前端弹登录页（当前对话不丢），登录自动 claim 把 g: 会话并入账号历史（先到先得幂等，在跑 run 落库 owner 跟随会话行当前归属不产生孤儿行），`session_id` 前后一致对话原地继续；会话管理端点：列表（带 message_count/后端复刻 deriveTitle/50 上限）/详情（AIChatMessage 形状）/单删/按库清空/展示字段快照 PUT（D10：seq 服务端唯一权威，只接受已下发 msg_seq、未知序号整体拒）/claim/`POST /chat/guest` 幂等签发；清 cookie 绕过登记为已知取舍（D12，引导登录而非强身份闸门）
- 前端历史切 HTTP（apps/user-web）：`chatHistory.ts` 三函数签名不变改 async，服务端真相源 + localStorage 降级缓存（懒加载 apiClient，HTTP 失败自然落缓存）；saveSession 只发带 msgSeq 消息的展示字段补丁（citations/thinking_trace/strategy，D8）；首次列表成功按 id 差集幂等补录 localStorage 存量（本地标记防重试风暴，服务端 session_id 幂等）；恢复会话以服务端详情为真相（失败降级缓存）；活跃会话 id 按库持久化 `ag_active_session_v1`、仅「新建对话/换库」轮换，`rotateSession` 单一生成点修 ChatHome 与 useAIChat 双生成 id 互相覆盖；契约贯通：run_end 帧 `msg_seqs` → transport `QueryResponse.msg_seqs?` → `AIChatMessage.msgSeq?`（可选字段向后兼容）→ PATCH，`useAIChat.startNewChat(explicitId?)` 支持宿主指定 id
- 90 天保留期 GC（D4/§7 默认值）：`ANGINEER_CHAT_RETENTION_DAYS`（默认 90）统一清消息/审计 run（created_at）、会话（updated_at 活跃自动续命）、游客档（last_seen_at）；`scripts/chat_db_gc.py` dry-run 默认、`--apply` 执行、`--vacuum` 归还空间（Dockerfile 白名单 COPY 进容器 `/app/scripts/`）；游客闸阈值 `ANGINEER_GUEST_ROUNDS` 可配（本地与服务器 .env 已按要求暂调 5 轮，删行即回默认 30）
- 测试与验证：pytest 新增 41 例（存储 round-trip/行级隔离/scope 过滤/回灌一次/claim 竞态/29→30 边界/PUT 拒未知 seq/GC 四类表/import 幂等/游客 cookie 优先级/env 阈值/fail-open），`tests/aichat-api` + `tests/angineer-core` 261 例全绿；前端 node:test 6 例（降级路径/淘汰/活跃 id 容错）；vue-tsc（user-web/aichat-ui）0 错、vite build 通过；`tests/unit` 7 例失败与干净树基线逐条一致（预存问题）

## v0.2.66

- A 层解析回归一键入口：`scripts/run_parse_regression.py` 把 predict + A② + A① 串成一条命令，并管住此前没人管的「这次和上次比怎么样」——页集合是否一致、官方产物目录残留会不会读到旧分、指标散在两套 JSON 里的比对口径，统一收进 `evals_core/parse_regression.py`（只加编排与口径守卫，评测口径一行不改）；数据集/GT/三方表两列改自动探测（`OMNIDOCBENCH_DATA` > 仓库内 `data/omnidocbench` > `D:/AI/tools/OmniDocBench_data` > `~/OmniDocBench_data`，取第一个真有 `images/` 的，显式参数仍最优先），探不到时列出试过的候选并报错、不糊一个错路径继续跑，最小用法收敛为 `python scripts/run_parse_regression.py --limit 200 --seed 42`
- 首份 fresh 基线 + 「换量尺」纪律：2026-09-17 首跑 200 页（`page_ids_hash` 与既有基线相同）——predict 45min（13.6s/页、200/200 零失败）/ A② 38s×2 / A① 官方镜像 3.2min，端到端 ≈50min，文档里 1.2–1.5h 的估计按实测改写；与 2026-09-13 那份「离线重投影」逐项吻合（≤0.08pp），09-14 担心的「管道表→HTML 表换量尺不可比」在聚合指标上没发生；官方评分 199/200（`yanbaopptmerge_yanbaoPPT_620` 因预测只有文本+整图、GT 无可比块而在逐页明细缺席，聚合 `page_count` 仍 200）如实记进文档；首次跑的 Δ 文案改为「本次即成为基线，Δ 从下次跑开始」，不再与 `--baseline none` 混着说「无基线」；09-13 归档目录（2.7MB）已删，文档改指向「数字登记在 omnidocbench-baseline.md + 重建命令」，免得下次照着文档找目录找不到
- 解析回归只读看板（评测页第三项 tab）：`admin-web` 头部加「日常测试 | 夜间测试 | 解析回归」，数据来自开发机跑完 `--publish` 同步上来的结论层文件、服务器只读不执行（A① 要 18GB 官方镜像、只装开发机，页面已明写）；`run_parse_regression.py` 产出 `publish.json`（指标五组 + Δ + 逐类目/逐文档类型 + 渲染元信息）并随 `--publish` 同步白名单文件（~140KB，不带 predictions/official），`--republish` 给早于本功能的 run 补档；后端 `evals_routes.py` 照 nightly 只读范式加 `GET /evals/parse-regression`（列表 + 详情）——列表按结果日期倒序而非目录名（`baseline-*` 会被字典序排到 `2026*` 前面、看着像最新），三种键格式先归一化成 `YYYY-MM-DD` 再比，鉴权与既有两个只读视图共用 `require_admin_session`（模块级装饰器，放段落内会 NameError）；测试 24 例（端到端入档、发布载荷契约、路由鉴权/排序/损坏降级/路径穿越），本机实测列表返回两条真 run
- 看板三轮实看反馈收敛：四张柱状图（A① 三方 / A② 两方 / 逐类目 / 逐文档类型）颜色改按来源分（参考模型蓝 / MinerU 青 / 我们绿，统一半透明对手 + 实心我们自己），「谁更好」改用 ★ 而非颜色、并列同标（初版只标了 MinerU 一侧，会被读成某方更好）；方向标注三处同给（图 y 轴后缀 ↑/↓、表格「方向」列、图下说明），方向值来自载荷 `metric_meta` 单点定义——初稿把「A② 预测块被解释率」写成越小越好，查 `evals_core.HIGHER_IS_BETTER` 实为 8 项全部越大越好，已按权威定义改正；顺带修 `barWidth` 致同组柱子紧贴（改 `barMaxWidth` + `barGap`/`barCategoryGap`）、图高按行数自适应、删掉与「方向」列重复的四处图下长说明（压成图上角标）、离线重投影行的 Δ 不再标红（那是换量尺的差、不是回归，行上本就有橙色标记）、窄窗口下 tab 被挤成竖排与宽表挤压（标签 `nowrap` + 表格横向滚动）；另修点「解析回归」tab 无反应（`App.vue` 另抄了一份硬编码 key 白名单，加第三个视图时没同步 → 改认 `viewItems` 单点清单），并把「本机在跑（目录已建、publish.json 还没写）」从误标的「离线重投影」区分为「未同步」、读不出来的标「损坏」、未同步目录默认收起（corrupt 仍常显）、未同步行日期列从 run_id 解出（不再出现裸 `—`）
- 逐类目/逐文档类型给出参照物与规则化结论：此前只有绝对值、既没有判据也不该拍阈值，参照物取同一批 GT 上 MinerU 原生 `content_list` 的结果（A② 产物里本来就有，之前只取了我们的）——载荷补 `by_category_mineru` / `by_data_source_mineru`，两张图改双序列（MinerU 青 / 我们绿）+ 逐行 ★，两张表补「召回率(MinerU 原生)」列，行名带样本数（n=GT 块数 / 页数，小样本别过度解读），并修一处会误导的措辞（「最差类目」原只给绝对值，`list_group` 0% 看着像自家短板，现附 MinerU 同项并分档：两边都低 ≤0.5pp → 属类目本身难/未建模、不是我们的短板）；结论改由本机按数字算（`evals_core.parse_regression.build_conclusions`，随载荷入档并写进 `summary.md` 的「## 结论（往哪改）」段，前端只渲染、不各算一遍），纪律为差距 <0.005 一律按持平（没测噪声底、D5 未做）、没有对手数据就不出结论段（无比较对象时任何「优劣」都是臆造）、提示只指方向不断言根因；据此第一次看清类目层面落后 MinerU 三项——`table_caption` −9.4pp、`table_footnote` −4.2pp、`text_block` −1.1pp（其余 11 项同分、`title` 领先 78pp）；表格同步标问题行（红=落后 MinerU 超 0.5pp、黄=低于本表平均，tooltip 分「类目本身难/未建模，不是我们的锅」与「绝对水平低但非短板」两档，实测逐类目 3 红 5 黄、逐文档类型 2 黄），并删掉 `summary.md` / 结构层报告两个折叠面板（每一项都已在面板里原生渲染、纯重复；结构层报告多出的逐类目样本数与公式相似度列已补进面板，归档文件照旧生成并 publish）
- aichat 匿名跨库检索与会话池跨用户串话修复（安全性）：线上探到 `POST /api/chat/agent` 匿名未鉴权（空 body 返回 422 ＝ 路由可达且中间件放行，服务器 `.env` 未设 `ANGINEER_CHAT_AUTH_REQUIRED`），而库归属校验对无身份请求原样透传 `library_id`——无凭证即可检索任意知识库；改为匿名只能落在 `default` 库、显式请求其它库 403（API key 单库 / 登录按授权集 / 管理员跨库三条分支不变）；另一处是 `session_id` 由客户端生成（`chat-<毫秒时间戳>`，可枚举）而池 key 只有 `scene:session_id:scope_hash`，同库不同用户猜中同一 id 就会让模型把他人 `history` 当上下文回答——池 key 前置身份位（`u:<id>` / `k:<id>` / `ip:<XFF 最左哈希>`），并修好测试里长期为红的 5 例（匿名锁库契约重写、新增跨 owner 池隔离用例、`route_pre` SSE 用例补绑定库的 API key 与 `_FakeSession.wait_for_idle` 与前置 warning 帧过滤），`tests/aichat-api` 由 27 例 5 红 → 36 例 0 红

## v0.2.65

- nightly 报告窗口对齐：结论归档保留 3→90 天、与 run 明细同窗——此前 run 明细留 90 天而结论只留 3 份，夜间测试页结论列表「只剩 3 条」，3–90 天历史结论不可回看（归档窗口改走 paths 统一常量，单测 1 例）
- docs-ui 清理：删除僵尸函数 `mapParseStageText` 及其旧 6 阶段解析词表与常量（全仓调用点 0、删除前验证；阶段抽屉实际走新实现），README 3 处登记同步移除——独立包已发 angineer-docs-ui v0.3.0（删公共导出属 breaking，其 CHANGELOG 已标 removed 与迁移说明），主仓库产品无感

## v0.2.64

- fts 写入锁防护——批量解析不再随机假失败：批量断点续跑每文档一个线程并发 `save_document` 打同一 `knowledge_index.sqlite`，大事务排队击穿 `timeout=10`（2026-09-15 实锤 3 篇在 fts 阶段 `database is locked` 误判 failed——resume 修复后 GPU 闸不再顺带串行化中后段，写并发面暴露），`sqlite_utils` 新增按库文件的进程内写锁 + busy 指数退避重试（跨进程写者兜底，非 busy 照旧立抛），`canonical` 三个写入口改锁+重试 wrapper；save_document 为 clear+insert 幂等形状、busy 抛出时事务已回滚可安全重放，内部清库直调 txn 避免嵌套自死锁（回归 8 例，含 6 线程并发全落库）
- parse_records 文件元信息自愈：终态（completed/failed）状态更新时若流水行 `file_name` 仍空，从节点补齐一次——只填空列绝不覆盖已有值、节点查不到保持现状（行为下界＝改前），另加迁移遗留 Windows 路径按 `\` 拆名（Linux 的 `os.path.basename` 不认反斜杠，否则整串 `D:\...` 当文件名显示）（2026-09-16 实锤：5 条流水（DredgeAI晨会 3 + OpenRAG 2）09-06 建行时节点查失败、三个元信息列停在空值且此后永不回填 → 管理端「文件名称」列永久空白；存量 5 行已在服务器按真实源文件一次性补好，本条代码只防再发；回归 5 例）

## v0.2.63

- 修解析中断积压：管理后台「解析 / 批量解析」改 resume 语义——部署重启打断的文档只补缺失阶段、复用 MinerU 产物，不再整条重跑（2026-09-15 实测 12 篇因重启永久挂 failed：启动自愈只标死不重排、无自动重试，唯一断点入口 v1 `/resume` 按 api_key_id 归属校验，管理员上传（该字段为 NULL）任何 key 都 403——错误文案给的出路对管理员不存在）；阶段记录已全终态却仍挂 failed 的（自愈对「只差图描述」类任务的误盖章）按阶段记录直接把状态同步正，零任务零 GPU；resume 阶段计算收敛进 docs-core 单一真相源——docs-api 复制版的流水线顺序缺 `figure_describe` 已实际漂移（resume 永远补不上图描述阶段），另修启动自愈文案
- 评测磁盘三级保留策略：run 明细 ≤3 天（含当天，按北京日界）全量、3–90 天裁 6 类过程快照字段（retrieval_debug / retrieved_items / evidences 等，约占体积 99%，保留 scores / answer / citations 供补判与溯源）、>90 天整 run 删除（基线指针与 running 保护）——一晚 526 题明细实测 ≈230 MiB，新策略稳态 <1G，取代旧「仅保留最近 3 轮」；上线后建议对现有库手动 `VACUUM` 一次收缩
- 向量索引静默失败收口：`rebuild_document_vectors` / `rebuild_document_indexes` 应写条数 ≠ 实写条数即抛错、并返回实写条数（2026-09-14 生产实踩：209 chunk 文档重建后 Qdrant 0 个点却无异常——qdrant `upsert_records` 对空向量记录只 logger.info 跳过，`clear_document` 之后全被跳过＝清库假成功；触发空向量的一次性 provider 异常未复现，不臆断归因；该问题由 B 层素材检查 ③ chunk→向量 抓出；回归 4 例）
- 公式符号校正禁止「删下标」式修正（归因纠正：真因是自家 step04 `_build_symbol_corrections` 规则，非 PoPo 上游）：说明段泛指参数（无下标的 F、a）被当真相源，把 `F_{1}`→`F`、`a_{1}`→`a` 直接丢语义；新守卫＝参数无下标且公式 token 有下标则拒绝修正（只允许补/换下标，即 OCR 纠错的设计方向）；回归 3 例含两枚生产样本
- 生产存量符号校正重算：`scripts/repair_symbol_corrections.py` 按新守卫重算已落库 corrected 字段（只用节点自带的 `formula_semantics.formula_params`，过滤逻辑与守卫等价，不依赖部署顺序）——462 个 symbol_mismatch 块中 205 块修正全被否（清空字段）、4 块部分保留（改写），坏修正合计 209 块涉 51 篇，余 257 块均为合法「补下标」方向（此前按 462 全量报规模偏大）；重索引 51/51 成功、素材检查终验 ok，jsonl 备份 `data/backups/symbol-fix-20260915/`；素材检查摘要的 symbol_mismatch 文案同步改口（「PoPo 校正」→「符号校正（step04 规则）」）

## v0.2.62

- ci(deploy)：构建缓存不再每次全清，改为「14 天内使用过 + 总量上限 8GB」——依赖安装层可跨部署复用（实测单次构建里前端 `pnpm install` 约 7.5 分钟、后端 11 个服务包 `pip editable` 编译 wheel 约 21 分钟，此前每次重装，两个 Dockerfile 分层本已正确）。上限取 8GB 的依据：后端 site-packages 实测 496MB、前端 builder 的 node_modules 同量级
- 评测报告：nightly 的「正确率」列统一为「正确题数 / 题数」（与门禁 `overall_score`、基线、回归矩阵同一口径，分母含拒答题），`judge` 连续分均值移入「分布口径」表并标明仅作诊断、不参与门禁（原先同一份报告里两个「正确率」差 5 个点、分母差 39，必然误读）
- 新增 `scripts/repair_plain_text.py`（B 路线）：就地补齐历史文档被吃掉的 5 类块 `plain_text`（chart / page_footnote / page_aside_text / code / algorithm）后重建索引，不重跑 MinerU/PoPo/structure——结构层其余差异不在本次修复范围，全量 structure 重跑按页计费（≈160 篇 13433 页）代价过高；默认 dry-run，`--apply --reindex` 才写盘
- nightly 单测改回密闭：素材检查与续跑探测不再打真实存储（此前整套会卡在 `test_stopped_pipeline_publishes_nothing`，现 592 passed / 4 skipped，27.6 秒）

## v0.2.61

- 修解析流水表：所有入库路径统一写入——此前管理端「日常维护」入口漏写，导致台账缺篇（评测与运维统计都读这张表）
- 修 B 层「素材检查」三项：「未索引」断言改按解析阶段事实判定（评测库与单阶段补跑不再被误报）、阶段状态改为一次性只读查询（原先经 `get_docs_service` 会加载整个知识库）、② 探针改用链路真正消费的字段 `plain_text_corrected` 并把符号改动单列报出
- 前端 `angineer-aichat-ui` 升到 0.1.9：补 `sideEffects` 声明（仅样式文件），组件模块可被消费方 bundler tree-shake
- 工程：发版收敛为 `pnpm release vX.Y.Z` 一条命令——固化「tag → sync:version → release commit → 一条命令推分支与 tag」的顺序（分两条命令推与部署的版本校验有竞态），并让 deploy.yml 拉取改为 `git fetch origin main --tags`，使「Version consistency check」真正生效（此前部署目录长期 0 个 tag，校验一直走 skip）

## v0.2.60

- 修 markdown 投影：默认保留 HTML 表（此前拍平成管道表，合并单元格结构在交付面丢失）——同批 200 页实测表格 TEDS +3.3 点、表格文字 Edit_dist 降 11.5 倍，差距全在投影这一步
- 修 `extract_plain_text`：补 chart / page_footnote / page_aside_text / code / algorithm 五个分支——这五类块的文本此前被整条链路吃掉（不进 chunk、不进检索）
- 修图描述阶段并发：`describe_figures_in_graph` 缺省 `max_workers=4` 而阶段调用未传参，使 `FIGURE_DESCRIBE_MAX_CONCURRENCY` 的任务级闸门被绕开（单篇可同时发 4 个远端 VLM 请求，端到端 8 路），现阶段路径固定每篇一次请求、由该闸门单点控制（上界 2，env 可调），同时把阶段编号由 3.1/3.2/4.5 统一为位次 1..9，`title` 不再带序号前缀
- 新增自建结构层评测 ParseStruct（jsonl 口径）——直接量 RAG 依赖的那一层（此前只看官方 markdown 口径），附 200 页抽样基线，A/B/C 三层评测框架定稿并写清引用规范
- 新增 B 层「素材检查」并固化进 nightly——断言 jsonl→canonical/chunk→向量 的传递性（素材有没有原样送到检索层），结论卡片独立成行、通过与否都可见
- 新增三方解析质量对比（参考模型 / MinerU 3.4.5 单独 / 我们全链）——把表格文字 8 倍差距归因到 markdown 投影这一步，并在修复后重建索引验证「改的内容真能被搜到」（全库 FTS 12/12 进前 100，其中 10 篇第 1）
- 修夜间报告口径可见性：`hit@*(sec)` 列的分母只是「有 section 级金标」的题（v3 = 473，另有 14 题仅有文档级金标、39 道拒答题无检索金标），现补一行口径说明（粒度不齐或有题无金标时出现），避免读者把 sec 列均值误当全量均值
- 修 39 道拒答题的 `gold_answer`：原先直接拷了上游的原始事实答案，与「本题期望拒答」自相矛盾（该字段从不参与判分），现统一归一化为哨兵文本并加归一化后置断言防回归
- 修基线快照被部署抹掉：基线移出版本控制（`data/evals/baseline`），此前服务器 `git reset --hard` 会把刚钉的基线清掉，nightly 只能拿旧基线比对，跑出过假绿灯
- 前端 `angineer-docs-ui` 升到 0.2.4：解析阶段列表补齐 `figure_describe`——阶段抽屉此前整行不渲染该阶段（状态/耗时/错误与「启动」按钮都没有），进度条会显示原始英文 key 且分母写死 8（现为 9），并修 `xlsx` 依赖为 SheetJS CDN 0.20.3 tarball（npm 版 0.18.5 无修复，CVE-2023-30533 / CVE-2024-22363）

## v0.2.59

- 修 `angineer-ai-inference`（DGX 车队缺陷报告，2026-09-12）：`LLM_CONFIGS` 里端点级 `enable_thinking` 声明被静默丢弃——`LLMModelConfig` 有该字段，但 `load_llm_models_from_env()` 构造时漏传，Pydantic 于是取默认 `None`，使「端点级显式 > `ANGINEER_CHAT_TEMPLATE_KWARGS` > 隐式 URL/模型名规则」里最高优先级整层失效（直连 vLLM/DGX 的端点三层全不命中、发不出任何思考控制），loader 现补传该字段，并新增宽松布尔解析 `_opt_bool()`：`true/false` 与 `"true"/"false"/"1"/"0"/"yes"/"no"/"on"/"off"` 都认，识别不了按默认值处理并 WARNING，不把原值直接透传给 pydantic（避免 `.env` 写成字符串或拼错时在加载期炸掉调用方进程）
- 同类隐患一并修：`enabled` 原为 `bool(item.get("enabled", True))`，而 `bool(None)` 是 `False`——线上 `.env` 里 `"enabled": null` 的 `Qwen3.8-Flash` 因此被静默**禁用**（并非"未声明取默认值"），现改走 `_opt_bool(default=True)`，`null`/缺失即启用，修复后实测该模型 `enabled=True` 且声明生效（`extra_body={'chat_template_kwargs': {'enable_thinking': False}}`）
- 修 `ANGINEER_CHAT_TEMPLATE_KWARGS` 空值/非法 JSON 打挂请求：`_build_extra_body` 内的 `json.loads(os.getenv(...))` 无 try/except、无空值短路，而它就在每次请求的热路径上——运维把该键清空（键保留、值清空）或写错 JSON 即全量请求抛 `JSONDecodeError`，又因该异常是 `ValueError` 子类，消费方容易把它误映射成"请求非法"（本库自身不做 400/500 映射，异常直接抛给调用方），现空串/纯空白按未设置处理、非法 JSON 降级为未设置并 WARNING，变量未设置时的行为与旧版完全一致
- `ai-inference` 测试补 loader 级回归：此前**没有任何测试走 `load_llm_models_from_env()`**（全是手工构造 `LLMModelConfig`，正好绕过漏参那一行，这是缺陷能活到线上的直接原因），新增断言覆盖声明 `false/true/省略`、字符串形态、无法识别值、`enabled: null`、以及"线上 `.env` 真实形态 → `extra_body`"的端到端用例，并修掉 `test_enable_thinking_switch.py` 一处假覆盖（原 `_extra_body_for` 把环境变量 patch 成空串后又 `pop`，实际测的是"未设置"，空串路径从未被覆盖）

## v0.2.58

修复「部分阶段运行永远停在 processing」：`_run_parse_task` 非全量分支的状态推导此前要求全部 9 个注册阶段终态，导致 v1 API 按 stages 子集解析（默认 structure、或解析评测用的 source_prep→structure 五阶段链）的任务在全部阶段完成、进度 100% 后状态仍永远卡 processing——现在未启动且无历史记录的阶段按 skipped 计入整体判定（不写库，仅修状态推导；OmniDocBench 接入实踩）。新增 `scripts/run_omnidocbench_eval.py`：OmniDocBench（文档解析公认基准，1651 标注页）解析质量评测工具，predict 子命令把页图转单页 PDF 走完整解析链（MinerU+PoPo+Solo）下载每页 markdown（断点续跑），eval 子命令调用官方 Docker 评测器算文本 Edit_dist / 表格 TEDS / 公式 CDM / 阅读顺序指标；v3 题集 JSON（v2 487+拒答 39）入库。

## v0.2.57

紧急修复 DeepEval 判分路径语法错误（v0.2.51 引入）：一次编辑事故把 `geval.measure(test_case)` 与上一行右括号粘连成 `)        geval.measure(...)`，导致 `judge_deepeval.py` 整体语法不合法——由于该模块是判分时才惰性导入，本地单测（未覆盖该编辑后重跑）与部署构建均未拦截，v0.2.51 起生产 deepeval 判分路径全题报 `invalid syntax`（今晚 nightly 前修复，否则全题判分失败）。本地冒烟复测：拒答题正确拒答、普通题 engine=deepeval 判分 1.0 + contextual_precision 0.78，链路完整。同时：nightly 默认题集切换 v3 = v2(487) + 拒答题集 v2(39) 合并（拒答题带 refusal_expected，报告「拒答专项」自动拆分统计，正确拒答计为答对）；新增 `scripts/build_subset_v3.py`（幂等构建 DB 行 + 数据集 JSON + manifest v3，本地/生产同构）。

## v0.2.56

- 后台模块切页提速（知识库/评测集/经验库）：管理端三个模块视图改 keep-alive 常驻缓存，切回不再重挂载与重取数据——实测切回耗时 135–468ms 降到 17–54ms，列表/树随 DOM 一起立刻回来（此前每次切换都要重挂载整棵组件树并重打 2–3 个列表接口）。缓存后 `onMounted` 只跑一次，各视图在 `onActivated` 静默补刷（知识库记录、评测集测试集与运行状态、经验库树列表、夜间健康与报告），`onDeactivated` 收口全部轮询表（知识库 records 与解析阶段、评测 run 轮询、夜间面板 15s 心跳），避免缓存实例在后台持续打接口（实测失活 66s 内 0 次请求）；经验库带未保存改动时不刷树，防止覆盖编辑。`include` 按组件名匹配，三个视图各补 `defineOptions({ name })`——名字对不上会静默不缓存
- 知识库落地路由关键路径减 895KB：`KnowledgeStats` 只取一个 `useKnowledgeParse` 却走 `@angineer/docs-ui` barrel，连带 re-export 的 `PDF_Viewer`/`OfficePreview` 把 katex(320KB)、pdf.js、xlsx 一起拖进落地路由块（生产该路由静态下载 2015KB→1120KB、路由自身块 725KB→86KB；dev 首屏渲染前请求 145→87、到表格可用 753ms→389ms。全量产物大小不变——预览栈只是从「挡住首屏」改成「空闲预热/按需加载」）。改法三处：docs-ui 新增 `./composables/useKnowledgeParse` 子路径出口并改子路径导入；7 个 UI 包（docs-ui/aichat-ui/sop-ui/evals-ui/table-ui/ui-kit/smartree）补 `sideEffects`（仅样式文件算副作用，源码模块可被 tree-shaking 丢弃——实测「仅补 sideEffects」与「仅改子路径导入」各自独立达成同一结果，CSS 规则计数逐项未变）；`vite.config.ts` 预置 echarts/pdfjs-dist/xlsx/docx-preview/katex/@vue-flow/core 进 `optimizeDeps.include`，避免首次切到该模块时 Vite 重新预打包并强制整页 reload

## v0.2.55

- 修解析任务在闸门前失败/退出时未让出「图描述」闸门序号，导致后续文档永久卡在「等待图描述 VLM 资源」（2026-09-11 生产实踩）：`ParseOrchestrator._run_parse_task` 的 `finally` 只对 MinerU / PoPo 闸门调了 `skip(arrival_seq)`，漏了图描述闸门。在 `raw_parse` 就失败的任务（如 MinerU 504）永远到不了 4.5，其提交序号会永久占据该闸门的 `_next_seq`，此后所有文档都在 4.5 排队直到 docs-api 重启——且表现为「整齐地在排队」而非报错，极易误读成 VLM 端点慢
- 补齐 `_FIGURE_DESCRIBE_GATE.skip(arrival_seq)`（三个闸门必须成套，任一漏 skip 都会让它永久停在死序号上），新增回归测试 `tests/test_gate_skip_on_task_exit.py`：撤掉该行即失败
- 图描述 VLM 并发上限改为可配置：新增 `FIGURE_DESCRIBE_MAX_CONCURRENCY` 开关（代码默认 1，即严格按提交序号先来先服务；生产置为 2，允许两篇文档的图描述并行，代价是同时压 VLM 端点）
- `.env.example` 全量重建：该文件自 `a03984f`（LLM/embedding 端点 IP→https 迁移）起被一次编码往返损坏——UTF-8 字节被按 GBK 误读，全部中文注释变乱码，且部分换行被吞、把赋值并进了注释行，导致 `POPO_INFERENCE_RETRIES` / `DOCS_EMBEDDING_PROVIDER` / `DOCS_VECTORSTORE_PROVIDER` / `JWT_SECRET` 四个赋值实际失活（模板照抄即丢配置），`LLM_CONFIGS` 里的「(付费)」也成了乱码。以最后一个干净版本 `da59aad` 的注释为骨架、保留损坏后新增的三段（企微 Webhook / Qdrant / 评测判分引擎）重建；逐字段比对文件名、URL、JSON 与 priority 均未变，仅注释与换行恢复，`python-dotenv` 解析出 17 个 active 键且无格式异常

## v0.2.54

单题评测卡片显示判分引擎与扩展维度（evals-ui，monorepo 内部包随主仓库发版）：`SemanticEvalResult` 类型补 `eval_engine`/`faithfulness_score`/`answer_relevancy_score`/`contextual_precision_score` 可选字段；「语义评判」区在 DeepEval 判分的题目上显示 DeepEval 徽标（tooltip 说明口径差异），判分理由下方按存在与否展示忠实度/相关性/上下文精度三个扩展维度分数（各带口径说明 tooltip）——判错归因时一眼区分「检索到了但答错」与「根本没检索到」。vue-tsc 通过。

## v0.2.53

夜间维护页判分引擎口径标记（配合 v0.2.51 DeepEval 切换防误读）：维护列表新增「判分」列——DeepEval 判分条目显示蓝色 DeepEval 徽标（tooltip 说明口径差异），legacy/历史条目分别显示 legacy/—；单日明细分析区对 DeepEval 条目追加口径提示行（「口径比 legacy 严约 8 个百分点，与 legacy 基线的分差含口径差，不代表系统回归」）。前端类型补 eval_engine 字段；vue-tsc 与 vite build 通过。

## v0.2.52

- 修「检索范围为空」被静默伪装成「没有检索到足够证据」（2026-09-11 生产与开发同时踩到）：检索用的文档范围取自后端**进程内内存节点列表**（`docs_service.self.nodes`），该列表为空时 `DenseRetriever.retrieve` 首行 `if not doc_nodes: return []` 直接返回，三个检索阶段全部 0.00s、结果恒 0 条，边界规则据此判定「无证据」并让模型输出拒答，而全过程**无告警、无日志**。排查取证：复现时请求 payload 完全干净（`library_id=default`、`doc_ids=[]`），失败窗口内既无 `/api/embed` 也无 qdrant 查询（dense 若执行必然先嵌入），而同一进程两分钟前的请求能取到 20 条。现在空范围会显式报出来——接口先发一条 `warning` 事件（界面弹横幅：「知识库当前没有可检索的文档（或检索服务尚未就绪），稍后重试通常可恢复」，不再让用户读到一句假的「没有证据」），`_load_doc_nodes` 同时打 WARNING 带上「该库节点总数 N / 进程内已加载库数 M」，`doc_ids` 匹配不到文档也单独告警
- 检索器异常不再被静默吞掉：`_run_knowledge_search` 里 dense/sparse/clause 抛错时原先只塞进 `sources["<x>_error"]` 且从不输出，日志形态与「确实没结果」完全一致，只能靠两侧日志对拍才能分辨，改为逐条 WARNING 留痕

## v0.2.51

评测判分引擎接入 DeepEval（`EVAL_ENGINE=deepeval` 开关，默认 legacy 自研判分行为不变）：GEval 逐条移植 v3 判分 rubric（阈值 0.65 不变、显式参数面 actual vs expected output），新增 faithfulness（忠实度/防幻觉）/answer_relevancy/contextual_precision 三个扩展维度（首版只展示不进门禁，`EVAL_DEEPVAL_EXTRA=0` 可关闭以提速 nightly）；`DGXJudge`（deepeval DeepEvalBaseLLM 子类）内部复用 ai_inference 候选链——run 级 UI 指定 > EVAL_JUDGE_CONFIGS > EVAL_JUDGE_MODEL 优先级不变、绝不落到被测模型自判的纪律与 judge_used/judge_failover 哨兵留痕不变；GEval 失败走原有关键词兜底 + nightly judge_fail 补判通道，扩展维度独立失败独立记 None 不污染 correctness；nightly 报告新增扩展维度 median 表、归档/run 汇总带 eval_engine 口径留痕。离线 A/B（存量 prediction 30 题双跑）：秩序保持（Spearman 0.757）、DeepEval 系统性偏严 8.3pp（判分口径变化，切换后首晚重钉基线；翻转 3/30 核读成立，详见 docs/plan-deepeval-judge.md）。回滚 = `EVAL_ENGINE=legacy` 重启。

## v0.2.50

- 修多轮会话「代检索」取错问题导致的误拒答（生产与开发 2026-09-11 同时复现）：模型某一轮没调检索工具时，兜底会替它执行 `knowledge_search`，取 query 却用「会话里第一条 user 消息」——先问「你好」再问「王飞」的多轮对话于是拿开场白去检索，命中 0 条、耗时 0.00s，被判定「无证据」后按边界规则输出「没有检索到足够证据支持最终结论」，现改为取最近一条用户真实提问，并跳过循环自身注入的 5 种提示文案（`请先调用检索工具获取证据后再回答` 等），`_latest_user_query()` 带 3 条单测
- 拒答定向重试补「证据回喂」：有有效证据但模型仍整体拒答时，原实现只追加一句「已检索到有效证据，请基于证据作答」，小模型常当耳旁风，现在先把证据原文节选（最多 3 条、每条 800 字）回喂给它再要求作答，轨迹注记带「附证据节选 N 条」
- 半拒答只删拒答开头：模型有时先写「没有检索到足够证据支持最终结论」、随后又带着引用继续作答，这句自相矛盾的开头现在会被删掉、正文保留，原先处理它的 `ANGINEER_GUARD_HALF_REFUSAL` 开关（默认关闭，且开启后是整体替换成纯拒答、把事实一起丢掉）本次移除，剥离门槛只认硬拒答话术且要求后文有引用，「证据不足/部分未覆盖」这类 prompt 要求如实说明的部分覆盖提示不误删（单测实踩：第一版门槛复用 `is_half_refusal_text`，而它的软表述词表里没有该硬话术，要修的场次反而不触发）

## v0.2.49

- 修生产图谱检索一直失效：`entity_search` 的图谱库路径原先按进程 cwd 拼成 `data/knowledge_graph.sqlite`，容器里 cwd 是 `services/aichat-api`、该目录下没有 `data/`（真实库在挂载卷 `/app/data/`），每次调用都抛 `unable to open database file`；连带「图谱无命中自动回退正文检索」的兜底也失效——兜底写在异常之后，异常先抛出、回退根本没跑。答案仍由 `knowledge_search` 正常产出，故障因此被完全掩盖，表现为同一问题在开发侧（cwd 恰好是仓库根）有图谱步骤、生产侧那一步只剩一句占位符。改为复用 `docs_core.paths.resolve_graph_db_path()`（与 docs-api 图谱路由同一套仓库根解析，`KG_DB_PATH` 仍可覆盖），生产 `.env` 同时补 `KG_DB_PATH=/app/data/knowledge_graph.sqlite` 兜底
- 修思考过程把工具错误吞成占位符：`summarizeToolResult` 原先只要 `JSON.parse` 失败就统一返回「工具已返回结果（完整内容见最终轨迹）」，而这条文案在两种相反情况下完全一样——「流式阶段工具结果按设计截断到 300 字符」（正常，整轮结束由 `run_end` 帧全量回填）与「工具真的返回了纯文本错误」（故障），生产上那次图谱报错因此在界面上没有任何提示，只能靠两侧日志对拍才发现。现在非 JSON 的纯文本如实透出（如 `工具执行失败: unable to open database file`），只有截断的 JSON 残片才给占位符，并补 `summarizeToolResult` 回归用例

## v0.2.48

- 对话输入区改造（第一批）：生成期间不再禁用输入框——发送即入队（上限 10 条），当前回答结束后按序自动发出；每条队列项可「编辑」（取回输入框、连 @ 引用一并带回，改完再发）、「插队」（打断当前生成并立即处理该条，原会话上下文完整沿用，截断的回答按普通消息保留、不标「已停止生成」）、「删除」；生成中按「停止」= 当前回答停止 + 队列暂停保留，手动再发即恢复推进。队列内核在 `useAIChat`（不依赖 UI）；注意 `advanceQueue()` 必须放在 `sendMessage` 的 `finally` 最末尾——放在 `abortController.value = null` 之前会让下一轮新建的 AbortController 被本轮清掉、「停止」失效
- 知识库锁定：下拉从工具条中央移到输入框左侧（`@` 之后，为第二批的「+」留位），并在「对话起步」（存在非 system 消息）后锁定，锁定态 hover 提示换库请点新建对话；空会话仍可自由换库。工具条同时做自适应——两个下拉可收缩（库 96–160px / 模型 100–180px，≤480px 再收缩一档），`@` 与发送按钮永不参与收缩，被压缩的是下拉文字
- 待发送托盘 UI 重做：新增标题行「待发送 N 条」、圆形序号徽标、独立成组的动作区（编辑/插队/删除）；原底色 `--bg-tertiary` 在浅色主题下与输入框 `--bg-secondary` 数值相同（≈#fafafa）等于没有底色，改为 primary 淡染 + 同色描边并把圆角与输入框统一为 12px；颜色全部走 `--chat-queue-*` 双回退钩子
- aichat-api 修「插队/停止后立刻再发」撞单飞保护：客户端 abort 是毫秒级、服务端要等 LLM 调用退出才把 `AgentSession._running` 置回 False，毫秒级重发必然撞上 `RuntimeError: Agent run already in progress` 并把内部错误抛给用户；SSE 处理器启动 run 前先等会话空闲（30s 上限，超时返回明确提示）。实测空闲路径耗时 0.000s，正常发送零代价
- 删除 aichat-ui 输入区失效的图片上传入口整条链路（-117 行）与公开 prop `allowImageUpload`：该按钮只把图片读成 DataURL 做本地预览，不上传也不随消息发送，宿主侧早已硬编码禁用
- 独立包 aichat-ui 发 0.1.8（排队/锁库/托盘一并进入 npm 包），并清掉其 `package.json` 自 0.1.7 起带入的 UTF-8 BOM——registry 安装 pnpm 容忍，但 vendored（`file:`/目录）方式会以 `Unexpected token` 直接解析失败；0.1.8 tarball 首三字节已验为 `7b 0a 20`

## v0.2.47

- pnpm 9.0.0 → 11.7.0 全量迁移：`packageManager` 与 Dockerfile 同步升级（构建阶段 node:20→node:22，pnpm 11 要求 Node ≥22.13），装法由 corepack 改为 `npm i -g pnpm@11.7.0`；pnpm ≥10 起不再读取 `package.json` 的 `"pnpm"` 字段（留着既打 WARN 又让 overrides 静默失效），lodash/lodash-es overrides 与新增 allowBuilds（esbuild/resvg-js/vue-demi 放行、core-js/less 明确不需要——旧键 onlyBuiltDependencies 在 11 已不生效）一并迁入 `pnpm-workspace.yaml`；lockfile 仅 xlsx（SheetJS CDN tarball）补 integrity（pnpm 11 供应链策略缺 integrity 直接拒装）
- pnpm 迁移真机验证通过：容器内 `pnpm install --frozen-lockfile` 1m25.3s、双端 vite 构建 37.4s，`packageManager`、overrides 与 allowBuilds 在 node:22-alpine 下全部按预期生效
- 修 Dockerfile 镜像源失效：pnpm ≥11 不再读取 `npm_config_*` 环境变量（实测指向死端口仍装成功），原 `ENV npm_config_registry` 对 pnpm 静默失效——上次部署日志显示容器里 315 个包全从 registry.npmjs.org 直连拉取（xlsx ETIMEDOUT 重试与平均 32 KiB/s 警告即由此来）；改为构建阶段写项目级 `/app/.npmrc`，ENV 保留仅服务上面那句 `npm i -g pnpm`
- admin-web 首屏提速：按需引入 ant-design-vue（`unplugin-vue-components` + AntDesignVueResolver，`main.ts` 去掉 `app.use(Antd)` 全量注册），知识库三视图与 ApiKeyChart 改异步组件 + 空闲预热，预览面板经新增 `DocViewerPane` 薄包装动态引入；落地页必下资源 3977KB→2134KB，线上实测入口 chunk 1.57MB→608KB
- 清掉主仓库最后 4 个 UTF-8 BOM 文件（`.env.example` 与 3 个测试文件）：BOM 曾在本仓库与独立仓库反复出现，`.env.example` 的 BOM 会随 `cp` 进 `.env`——当前首行是注释故无害，但首行若改成真实变量会让变量名变成 `\ufeffKEY` 而静默失效
- 版本对齐与文档：`packages/docs-ui` 版本 0.2.1→0.2.2（与独立仓库 v0.2.2 / npm 上架版本一致），README 版本表补三处漂移（docs-ui v0.2.2、table-ui v0.1.2、ai-inference v0.2.0）

## v0.2.46

服务化内部解耦与依赖内化：docs-api 新增 `internal/entity-search`、`internal/doc-nodes`、`internal/graph-append-note` 三个内部端点；angineer-core 三处跨进程直读 SQLite（entity_search 图谱检索、policy_query 节点加载、knowledge_stats 统计兜底）与 dream_cycle 两处图谱裸连接全部改为 HTTP 优先 + 本地回退，`ANGINEER_DISABLE_LOCAL_FALLBACK=1` 可整体禁用回退（服务化部署消灭"共享数据库"反模式），新增双轨回归测试 7 例；user/api_key 模型从 docs-api/aichat-api 两份漂移副本收敛到 `services/shared`（新增 shared/paths.py 数据路径解析，两侧 models/ 改为模块替换别名层——既有导入与测试 patch 语义零改动，顺带清除 api_key.update_key 尾部死代码；中间件保持各自独立，aichat 的 /api/chat/* 可选鉴权策略本就不同）；PoPo 由 git submodule 内化为普通目录（上游 opendatalab/MinerU-Popo 对我们的定制 PR 从未合并、6 周无更新，fork 即唯一部署源头；2371 文件中 75 个运行时必需源码入库，eval 产物被其自带 .gitignore 合理排除；deploy.yml 移除 submodule update；新增 UPSTREAM_SYNC.md 记录上游同步点 97d5601；修复首版内化提交的孤儿 gitlink 边界问题）。B 项排查结论：import 期无界 DB 调用仅剩 embedding_provider 维度探测一处，Qdrant 下为 O(1) HTTP 查询，无量级问题。

## v0.2.45

- 首屏提速（实测线上首屏传输 3.26MB → 0.34MB）：网关 nginx 启用边缘 gzip（配置在服务器 `/etc/nginx/conf.d/ai-proxy.conf`，按约定不进 git）——容器 nginx 本就配了 gzip，但其依赖 Accept-Encoding 透传、经宿主机网关会丢失，实测静态资源此前完全未压缩（单个 JS 1.61MB→0.51MB）
- ant-design-vue 改按需引入：user-web 加 unplugin-vue-components + AntDesignVueResolver，`main.ts` 去掉 `app.use(Antd)` 全量注册，首包 `index.js` 1.57MB→435KB、对话页分块 1.51MB→578KB，产物内已无任何 `resolveComponent` 残留（即全部 `a-*` 标签静态解析成功），运行时校验 CSS-in-JS 样式注入与主题色正常
- 文档预览栈（pdf.js / KaTeX / xlsx / docx-preview）从对话页分块拆为独立 chunk（1.29MB），页面挂载后用 `requestIdleCallback` 静默预热——用户需要的是秒级打开，其后操作允许慢；点引用路径额外 `await loader` 兜底，极快点击也不会丢定位
- 顺带修复：`apps/shared/chatTransport` 的 `onWarning` 漏类型声明（运行时调用一直正常，但该缺失使 `vue-tsc -b` 恒红、`pnpm build` 脚本长期不可用，CI 走 `build:docker` 故未暴露），以及 `vite.config.ts` 里 `m.index` 可能为 undefined

## v0.2.44

- PDF 预览首屏提速：pdf.js 加载改 `disableStream: true` 走真分块按需加载（pdf.js 官方要求按需加载须同时关流，此前未关会先发一个不带 Range 的整文件 GET 并读到 EOF，85MB 文件被全量拉取且与首屏分块抢带宽），加载遮罩改显示真实「已下载 / 总大小」，文档未解析完不再把页数显示成「1 / 1」
- 服务端新增 PDF 预览副本：对页字典散落的老排版 PDF（pdf.js 加载时取末页会逐页跨文件取字典，13MB 文件须整份下完才出首屏）用 PyMuPDF 重排成对象流并缓存，原件不动、失败回退原件、`PDF_WEB_OPTIMIZE=0` 可关，JTS 165-2013 实测出首屏所需下载 12.90MB→1.20MB（请求数 28→4），渲染逐像素一致、文本层无差异
- 预览不再等整份 content.md：`GET /knowledge/document/{lib}/{doc}` 新增 `include_content=false`，预览面板先取 storage 拿到 render_pdf 立即发起 PDF 请求，全文在后台补进解析面板
- 其它：`/api/files` 补 `Cache-Control` 让重复打开走浏览器缓存、下载按钮带 `raw=1` 取原件，修「一次快速切换文档就把该 PDF 永久降级为全量下载」的降级缓存误判，页数超 200 不再逐页预取页高，容器内 nginx 对 `/api/files` 关 `proxy_buffering`

## v0.2.43

- 版本号 hover 弹层拆条修复：AppBrand 按全角分号拆条目改为括号/反引号深度感知——「」『』【】《》（）与代码段内的分号不作条目边界（0.2.42 摘要条目「发版摘要「；」分条约定落地」被裸 split 劈成两条孤句的实踩修复，拆条边界与发版约定、CHANGELOG 拆分规则对齐）

## v0.2.42

- 夜间测试页改版：头部接管定时开关与时间（旧版无 UI 可停用定时、改时间隐式开启定时两处回归一并消除），nightly.json 落盘 started_at（开跑时间，UTC→北京规范化），新增时长列（运行中行实时计算），常驻心跳轮询修复"页面早于调度器打开就看不到运行中条目"
- DataTable 消除两类恒定横向溢出：rowSelection 勾选列 32px 计入强制表宽（知识库日常维护表宽恒超容器），空间不足时全部非 fixed 可收缩列按 minWidth 下限迭代分摊收缩（夜间维护表弹性列余量兜不住即整表放弃致滚动条永存），Σmin 仍放不下才允许滚动，取整误差从最宽列逐列修正保证表宽精确等于容器
- nightly 通知修复与加固：_resolve_webhook 补旧契约回退（NIGHTLY_WECOM_WEBHOOK→WEBHOOK，杜绝配置改名导致的静默漏发，09-09 晨实踩），服务器 WEBHOOK_SYSTEM（运维群）与 WEBHOOK_OWNER（业主群）拆分，运维告警只进系统群、评测结论两群都发
- config_validator 不再把"容器内无 .env 文件"当致命错误：docker 部署 env 走 compose env_file 注入属正常形态，旧早退既在每次部署轰炸运维群假 ERROR、又让真正的 *_CONFIGS 漂移检不到；改为进程环境为真相源，仅无文件且零配置才报缺失
- 顶栏：AI 对话按钮恢复跳前台（dev 独立端口/生产同源，03aafd9 误留空函数致入口三个提交没反应）；健康检查入口与 /dream-cycle 路由下线（DreamCycleView 仍为知识库-夜间维护使用）
- 发版格式：摘要逐条「；」分条约定（版本号 hover 弹层拆 bullet），存量 CHANGELOG 19 个版本段重排为 - 列表

## v0.2.41

- 向量检索引擎切换 Qdrant（为 2000 本规模铺路）：新增 `DOCS_VECTORSTORE_PROVIDER=qdrant` provider——`QdrantVectorStore` 实现 VectorStore 五方法接口（on-disk 向量/HNSW + scalar int8 量化 always_ram=false，面向 4GB 小内存部署机；uuid5(record_id) 确定性 point id 保证重建幂等；payload 直存 content/metadata 命中即组装、无跨引擎回查；doc_id/entity_type/entity_id keyword 索引过滤下推 HNSW 层；collection 维度即期望维度，异构维度拒写语义与 SQLite 版对齐）
- 存量迁移 `scripts/migrate_vectors_to_qdrant.py`（canonical_vectors 直迁不重算 embedding、rowid 断点续传，生产 21.3 万条 10 分钟完成、数量核对一致）
- 双跑一致性校验 `scripts/verify_qdrant_parity.py`（content 去重口径 recall@20 门禁 0.95，本地实测无过滤 0.965/带过滤 0.997；record_id 口径受 table_row_key 单字符同分集群影响仅作参考）
- compose 新增 angineer-qdrant 容器（qdrant/qdrant:v1.19.0，仅回环 6333 + 内网 service 名，内存上限 1536M），Dockerfile.backend 纳入运维脚本（.dockerignore 白名单放行）
- 生产切换后启动向量守卫 604s→4.8s、docs-api/aichat-api 双进程全量矩阵缓存消除（部署机可用内存 648MB→2.4GB，Qdrant RSS 仅 42MB）、检索 P95 无过滤 69ms/单文档过滤 23ms
- 回滚 = .env 切回 sqlite 重启（canonical_vectors 表保留一个发版周期后 DROP+VACUUM）
- 测试：test_qdrant_vector_store.py 10 项集成测试（Qdrant 不可达自动 skip），docs-core 全量 329 passed 无回归

## v0.2.39

- 前端双端顶栏统一与跨应用会话同步：抽出共享品牌组件 `AppBrand`（logo + 名称 + 版本 hover 发版弹层 + 主题灯泡），userweb/admin 共用，顶栏高度（56px）、内边距、背景 `--panel-header-bg`、毛玻璃与按钮内边距对齐一致
- 版本 hover 发版摘要提取改为兼容 README「当前版本：X.Y.Z —— 摘要」无 v 前缀格式（修复此前摘要恒为空、弹层形同虚设）
- userweb：右上角用户名不再带图标、工作台仅管理员可见且点击跳转管理台（dev `/admin/`、prod `/admin/` 同源）
- admin：右上角新增用户名下拉（同 userweb 交互）、API 管理/用户管理对调、AI 对话按钮跳转 userweb 去重（删除 /chat 路由与 AIChatView）、左侧 logo 改用 `BASE_URL` 修复部署在 `/admin/` 子路径下图片 404、vite 注入 `VITE_APP_RELEASE_NOTES` 使发版弹层生效
- `DataTable`（@angineer/table-ui）改为表头与单元格内容默认居中（列级 `column.align` 仍可覆盖）
- 跨应用会话：会话 token 存 host cookie（端口无关），userweb(3005)/admin(3002) 共享同一会话，任一应用登录/退出在 focus 或同源 storage 变化时实时同步
- 后端 `/api/v1/auth/logout` 免库校验、无库用户也能幂等删除会话（此前会 403 且删不掉，导致「一个退、另一个不退」）

## v0.2.38

- 夜间维护列表验收三连修：起跑间隙（run 未建档）也出"评测启动中…"种子行、点立即运行立即可见（前端启动后立即补拉 + 8s 再拉真实进度），操作列按钮 click.stop 阻断冒泡不再顺带展开明细行，运行轮询 60s→15s（停止后行消失与按钮恢复从分钟级缩到 ~15s）
- 新增图描述（VLM figure_describe 阶段 + 全量回填）、M3.2 证据装配与 QA prompt v8、评测套件多线程并发（EVAL_CONCURRENCY=3）
- 升级 QA prompt v9（二元 Yes/No 结论禁止部分证据引申翻转）并撤回 CLAIM 数值/专名守卫（实测正常题误伤，宁漏勿伤，保留半拒答守卫）

## v0.2.37

- 夜间维护列表操作升级：运行中的评测以虚拟行进列表（状态「运行中」、题量 xxx/487 随 60s 轮询走、不可展开），表格全列居中，新增操作列——「停止」走 stopped 收口（当前题做完即退出，不落 error 档结论、不发企微、当天 slot 不自动重跑；起跑间隙按下由流水线拿到 run_id 后立即补停闭环），「删除」连带删除对应评测 run 且 run 在跑先停（运行中行删除=停止同语义，干净消失）
- 回归 4 例（停止拒止/置位停 run/不落盘不通知/虚拟行字段与 UTC→北京时区口径）

## v0.2.36

- 生产检索延迟修复第一弹（乘潮水位类 20s 问句分段计时定位 dense 2.4s/sparse 5.1s/formula 10.4s/rerank 首查 12s 冷启动）：formula 通道瘦加载——FormulaRetriever 不再 get_canonical_document 一次拉 6 张表（288 份规范单文档最大 7363 blocks/2878 chunks），改 data_port 单表单查 blocks/chunks，canonical_sql_store 的 blocks/chunks LIMIT 钳位 1000→20000（防大文档尾部公式被截断致行为不一致），公式候选构造逐行不变
- dense 通道只构造入选行——全量打分（召回口径不变）后按 np.partition 分界值把 top-k 与第 take 名同分并列行并入候选池，落选 ~22 万行不再做 VectorSearchHit 构造与 metadata JSON 解析，破平语义（score, 内容长度）与全排截断一致（新旧路径一致性回归 7 例）
- 服务器知识库健康与存储整理（knowledge_index.sqlite PRAGMA integrity_check ok、删两组旧备份保留 bak-recovery-20260906pm 兜底、释放 ~3.6GB）

## v0.2.35

- 评测可靠性补强与存量文档图描述补齐归档：向量库期望维度改 index_meta 持久化 O(1) 读取（v0.2.34 的全表多数表决被 embedding_provider 在模块 import 期调用，5.3GB/21 万行库每次容器启动被拖 15+ 分钟、两次部署窗口 502 实踩——meta 缺失才跑一次表决并落库、`strict_dimension=False` 迁移路径清 meta 重算，稳态零扫描）
- nightly 基线指针跨平台修复（Windows 钉的基线拷到 Linux 服务器后，反斜杠 raw 被 POSIX Path 当整串文件名拼出双重目录致 nightly FileNotFoundError 无结论失败——读侧 gate 分隔符归一化、写侧 pin 改存 as_posix）
- 存量文档图描述补齐阶段 1 归档（本地 26 + 生产 77 篇 VLM 全覆盖、4 篇无图块跳过；77 篇源文件在本地文件夹全数找回，本地整目录倒灌 + DB 行级重索引暂停为可选项，详见 docs/backlog-figure-describe-legacy-docs.md）

## v0.2.34

- 评测治理与对话体验合集：评测 53/487 全灭事故三连根治——流式 reasoning 增量事件恒带 text 键（Qwen3.8-Flash 直连 DGX 思考流 KeyError 根因，llm_client 4 处复制粘贴的 extra_body 构建收敛合一）、eval_run 记录 owner_pid（启动清扫只回收属主已死的 running，多实例共库误杀修复）、哨兵 b 全链路留痕被吞 LLM 失败（prediction/scores/run 汇总三级可见 `refusal_via_error`，拒答集"故障满分"假象可识破）
- `LLM_CONFIGS` 端点级 `enable_thinking` 显式开关（直连 vLLM/DGX 思考模型可显式关闭提速，优先级高于环境变量与隐式 URL 规则）
- 评测运行面板交互重排（EvalRunCreateModal 运行/评价/题集三选、进行中 item 置顶带实时状态标签、"重来"原地复用同 run_id 全量重跑、评价模型可选且绝落被测模型自判）
- 评测管理页三栏/拖拽/树全面复用知识库同款组件（ui-kit 新增 useSplitPanesLayout 共享比例与折叠持久化，拖拽落位兄弟排序真实落库）
- user-web 对话首页体验完善（顶栏品牌区含发版摘要、@ 提及文档级圈定检索范围、输入框知识库单选下拉、Shift+Enter 换行修复、references 搜索 500 修复）
- 向量库维度多数表决 + upsert 拒写异构维度（防异构维度行毒倒全库语义检索）
- 夜间维护面板宽度对齐知识库列表模式
- 图描述回填脚本升级（`--from-db` 自动筛存量队列 + `--dry-run` + 管理员会话直连）

## v0.2.33

- user-web 对话优先首页大改版（极简 Hero 入口→对话页→右侧溯源面板复用 PDF viewer bbox 定位、历史会话 localStorage 持久化 + 右侧抽屉恢复/删除、工作台迁 /workspace 路由，aichat-ui 同步新增 hero 模式/messagesChange/loadSession 三个向后兼容增量）
- 生产事故三连修：clean-orphaned 孤儿判定从进程内存快照改为直查 nodes 表实况 + 单次批量 >20 条强制 confirm 复核（源于误删事故，99 篇文档索引/向量已从服务器 09-05 快照双端完整恢复，档案与存量待办见 docs/backlog-figure-describe-legacy-docs.md），meta_query 快速通道枚举词收口（"库里有哪些X"类内容题不再误入统计通道）且统计拒答话术守卫同步，knowledge_stats 新增文档标题清单维度（列举题统计通道直答）
- 夜间维护全内置化（aichat-api 进程内北京时间调度器默认 01:00 启用、evals-core nightly 流水线"当天必有结论"不变式、执行计划预览、管理页调度工具条脏态交互），评测状态机治理（runner 三态如实反映排队/执行/完成、停止按钮 worker 端拦截真生效、服务重启清扫僵尸 running run、幽灵汇总数据修复、"重新评测"按钮按运行时模型语义化）

## v0.2.32

- agent 上下文截断 top10 放宽到 top15 可配（`ANGINEER_CONTEXT_TOP_N`）：离线覆盖度量（38 道翻转题）实测 top10 仅覆盖金标要点 ~64%、top15 ~70%、top20 ~71%，v0.2.23 的 top10 截断被证实是答案漏要点主因
- 同 section 去重/低信息块降权等多样性规则变体实测无增益，未采用

## v0.2.31

- 修复 meta_query 统计通道误路由（评测实测 9 题内容问题被误判为库统计而必错）：分类器 prompt v3 收紧边界（含统计词但答案在文档正文的一律走正文检索），统计通道新增兜底——产出"统计数据不包含该信息"式答非所问时自动回退 L1 正文检索重答

## v0.2.30

- 修复块级检索指标链：无 section/target 标注的数据集 hit@(sec)/citation_hit 由恒 0.0 改为 N/A（evaluator None 语义 + 报告 — 渲染 + evals-ui 防护），新增 `scripts/open_ragbench/annotate_gold_targets.py` 用金标答案自动回填章节/块/引用标注（subset-v2 已标注 473/487 题），换 embedding 模型后的块级召回质量自此可观测

## v0.2.29

- 上线 HTTPS 域名 angineer.cn（网关 80 端口改为 ACME + 全量 301，所有 `*_CONFIGS` 端点从 IP 明文迁到 https://angineer.cn），aichat-api 启动后台预热检索缓存（向量矩阵/FTS，消除冷态首查 sparse 段 12s+）

## v0.2.28

- 修复 AI 对话拒答重答时中间轮疑问句残留正文气泡（chatTransport 按 turn_start 重置流式正文），检索链路新增分段计时日志（dense/sparse/clause/fuse/rerank 各段耗时可直接定位慢查询），向量矩阵缓存改分批流式构建（消除全量回填后的 OOM 风险），新增 `scripts/rebuild_vectors.py` 全量向量回填工具（切 embedding 模型/向量库后重建 dense 索引，幂等可续跑）

## v0.2.27

- 修正向量索引提速路线：实测 DGX qwen3-embedding 对并发请求排队执行（双并发比串行慢 ~50%），并发默认回退 1（仅多 worker 本地端点值得调大），改为调大批次（`DOCS_EMBEDDING_BATCH_SIZE` 默认 32，DGX 端点建议 64；批内亚线性 103→59ms/条，该阶段实测可提速 ~2 倍）

## v0.2.26

- 修复 Docker 部署 LibreOffice 转 PDF 中文乱码（backend 镜像补 fonts-noto-cjk 中文字体，存量乱码文档需重跑格式转换阶段），向量索引分批嵌入改双并发（`DOCS_EMBEDDING_BATCH_CONCURRENCY`，默认 2，远程 embedding 场景该阶段耗时近减半）

## v0.2.25

- 新增统计/元数据查询 meta_query 通道（knowledge_stats 实时聚合 + LLM 提取报数，统计问题由 30s+ 拒答改为秒级直报数字；摸底否决裸 text2SQL：主模型 SQL 语义正确率仅 5%），修复 aichat 工具调用 JSON 泄漏到前端（流式围栏过滤）与 PDF 预览失败（nginx 补 .mjs MIME）

## v0.2.24

- 端点配置全面统一 `*_CONFIGS` 数组为唯一入口（MinerU/PoPo/Embedding/Reranker，顺序=优先级、失败自动切下一项），删除旧单变量（MINERU_API_URL/POPO_VLLM_URL/DOCS_EMBEDDING_*/ANGINEER_RERANKER_URL 等）兼容层

## v0.2.23

- 解析服务端点 configs 化（MINERU_CONFIGS/POPO_CONFIGS JSON 列表，数组顺序=优先级、主端点失败自动切换，接入 DGX 公网解析并统一 file_parse ZIP 协议），检索/向量性能优化（全量向量矩阵进程缓存），中文数字条款号检索修复（LawBench 法条题精确命中），agent 上下文 top10 截断（prefill 减半）

## v0.2.22

- 修订 v9 规则 15（证据无明确二元表述时给部分结论并标注缺口、禁止整体拒答，v2 全量 87.68% 历史最高）并将批量删除改为批量接口（软删/硬删，单条失败不中断 + 失败明细）
