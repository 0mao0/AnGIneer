# P0 转曲表格单元格物理定位与续表规范化：阶段验收记录

日期：2026-12-26

状态：**本地修复和真实 54 页复测完成，待提交、发版、部署与线上重跑。**

## 修复内容

- `docs-core` 默认启用单元格定位；只有显式设置 `DOCS_TABLE_CELL_OCR_ENABLED=0` 才关闭 PaddleOCR 定位。
- 文本/数字页保留 PyMuPDF 读取到的真实单元格几何。
- 无文本层页优先用 PyMuPDF 矢量线/raster 闭合格定位；无法唯一确认的格才回退真实 OCR 行/行组证据，仍无证据则置空。
- 新增定位前的续表规范化：当相邻页的后续表节点完整承载前一节点重复吸收的整表/多表后缀时，裁掉前节点中的重复行，只保留其本页内容；后表节点保持原样。
- 规范化同步重建 `table_html`、`content_json.html`、`plain_text`、`table_semantics`，清除父节点的派生 `table_cells*`，并在节点上记录 `table_continuation_normalization` 审计信息。
- 规范化接入 `solo2json_pipeline` 的坐标 enrich 之前；stats 新增 `table_continuation_normalization`。不是只在测试或脚本中生效。

## 规范化结果

真实样张 61 个表节点中，规范化识别并修复 8 个重复吸收后续表的父节点：

| 父节点 | 后续表归属节点 | 裁掉重复行 |
| :--- | :--- | ---: |
| `doc-paradip:5:1` | `doc-paradip:6:1` | 44 |
| `doc-paradip:9:1` | `doc-paradip:10:1` / `11:1` / `12:1` / `13:1` | 176 |
| `doc-paradip:15:1` | `doc-paradip:16:1` / `17:1` | 71 |
| `doc-paradip:18:1` | `doc-paradip:19:1` | 41 |
| `doc-paradip:21:1` | `doc-paradip:22:1` | 41 |
| `doc-paradip:27:1` | `doc-paradip:28:1` | 35 |
| `doc-paradip:30:1` | `doc-paradip:31:1` / `32:1` | 66 |
| `doc-paradip:36:8` | `doc-paradip:37:1` | 3 |
| **合计** |  | **477 行 / 1513 逻辑格 / 1446 非空格** |

规范化前后保留了唯一的续表归属；不是按文本模糊删格，必须相邻页且整张后表行签名按顺序恰好拼成父表后缀才裁。

## 真实全量复测（规范化 + 默认 PaddleOCR 定位）

环境：本地真实 54 页样张 + 本地 PaddleOCR 8302。

| 项目 | 结果 |
| :--- | ---: |
| 规范化表节点 | 8 |
| 裁掉重复行 / 逻辑格 / 非空格 | 477 / 1513 / 1446 |
| 规范化后规范逻辑格总数 | 4115 |
| 规范化后规范非空格总数 | 3779 |
| 已定位非空格 | 3779（缺失 0） |
| 规范化后已完成定位的规范表 | 61 / 61 |
| 同页同 bbox 重复组（含忽略文字） | 0 |
| `page_idx` 错归到非所属页的非空格 | 0 |
| 定位来源：PyMuPDF 文本表 `pdf_table_cell` | 2987 |
| 定位来源：矢量闭合格 `vector_cell` | 765 |
| 定位来源：OCR 行/行组 `ocr_line` / `ocr_row` | 4 / 20 |
| 定位来源：PDF 文本连排格 `pdf_word_run` | 3 |
| 调用 PaddleOCR 的页面 | 8 |
| 本次含规范化的全量耗时 | 250.0 秒 |

关键样例：

- `doc-paradip:35:1`（block_seq 68）row=30,col=0 的 `Tender Fee Exemption Allowed`：已定位，bbox `[0.106618, 0.708649, 0.209559, 0.746212]`，method `vector_cell`，status `positioned`。
- `doc-paradip:36:8` 只保留本页 3 行（5 个逻辑格）；尾部 3 行归 `doc-paradip:37:1`，两节点各自在本页定位。

## 回归

- `services/docs-core/tests/test_table_normalization.py`：新增 5 个回归用例（相邻单表/多表后缀、不同列数续表、跨页模板不误裁、仅中间行命中不裁、幂等和 HTML/JSON/plain/semantics 一致性）。
- 表格相关测试（normalization + locator + cells + recovery/plain + semantics sidecar）：**74 passed**。
- 真实 54 页集成输出保存在 `.dsh-scratch/p0-full-normalized.json`。

## 尚未完成（不能宣称已交付）

1. 代码改动只在本地工作树；本轮尚未 git commit、未发 docs-core 新版本、未部署、未重跑线上原翻译任务。
2. 本地真实产物与用户报告的线上数字（0/212、0/102）仍需部署后用同一份重解析产物复核；本地已完成的是基于当前真实样张规范的 3779/3779 非空格全定位。
3. 栅格几何审计提示：个别页面 MinerU 规范表自身仍可能漏掉物理表中的内容（例如第 36–37 页的 Tender 表）。本修复解决“重复续表 + 现有规范格坐标归属”，若要保证整页每个物理格都进入规范表，仍需另立上游解析补格任务，不能把本次验收外推为整页物理格完整。
