import type { CitationReference } from './citation'

import type { KnowledgeTreeNode } from './tree'

export type KnowledgeStrategy = 'doc_blocks_graph_v1'

export interface ParseTaskInfo {
  id: string
  library_id: string
  doc_id: string
  status: 'queued' | 'processing' | 'completed' | 'failed'
  progress: number
  stage: string
  error?: string
}

export interface StructuredIndexItem {
  id: string
  item_type: string
  title?: string
  content: string
  meta?: Record<string, any>
  order_index: number
}

export interface StructuredNodeUpdatePayload {
  blockId: string
  plain_text?: string
  math_content?: string
  table_html?: string
  title?: string
  caption?: string
  footnote?: string
  parent_block_uid?: string | null
  derived_title_level?: number | null
  merge_into_block_uid?: string | null
}

export interface StructuredSplitSegmentPayload {
  plain_text: string
}

export type StructuredBatchOperationType = 'merge' | 'split' | 'delete' | 'relevel'

export interface StructuredBatchOperationPayload {
  operation: StructuredBatchOperationType
  blockIds: string[]
  targetBlockId?: string | null
  splitSegments?: StructuredSplitSegmentPayload[]
  levelDelta?: number | null
  targetLevel?: number | null
}

export interface StructuredStats {
  total?: number
  strategies?: Partial<Record<KnowledgeStrategy, Record<string, number>>>
  [key: string]: any
}

export interface DocumentStorageManifest {
  doc_root: string
  source_file: string | null
  parsed_markdown: string | null
  edited_markdown: string | null
  assets_dir: string | null
  raw_dir: string | null
  mineru_blocks: string | null
  history_files: string[]
}

export interface DocBlockNode {
  id: string
  block_uid: string
  block_type: string
  page_idx: number
  block_seq: number
  plain_text: string
  plain_text_corrected?: string | null
  bbox: [number, number, number, number] | null
  bbox_source: string
  derived_level: number | null
  title_path: string | null
  parent_uid: string | null
  derived_by: string
  layout_category?: 'content' | 'furniture' | 'attachment' | null
  document_part?: string | null
  page_role?: string | null
  derived_confidence?: number | null
  source?: 'text' | 'ocr' | 'formula' | 'table' | null
  confidence?: number | null
  image_path: string | null
  image_paths?: string[] | null
  table_html: string | null
  table_html_corrected?: string | null
  /** 原始表 HTML 来源；缺失时由同次解析产物恢复，不会是模型补写。 */
  table_html_source?: string | null
  table_html_recovered?: boolean | null
  math_content: string | null
  math_content_corrected?: string | null
  formula_number?: string | null
  formula_body?: string | null
  title?: string | null
  caption?: string | null
  caption_corrected?: string | null
  footnote?: string | null
  footnote_corrected?: string | null
  corrected_by?: 'user' | 'llm' | string | null
  corrected_at?: string | null
  symbol_mismatch?: boolean | null
  merged_block_uids?: string[] | null
  merged_bboxes?: number[][] | null
  page_bboxes?: Array<{ page_idx: number; bbox: [number, number, number, number] }> | null
  caption_block_uid?: string | null
  caption_block_uids?: string[] | null
  caption_bboxes?: number[][] | null
  footnote_block_uid?: string | null
  footnote_block_uids?: string[] | null
  footnote_bboxes?: number[][] | null
  content_json?: Record<string, any> | null
  rich_media_order?: Array<{ type: 'image' | 'table' | 'math'; path?: string }> | null
  table_cells?: Array<{
    row: number
    col: number
    rowspan: number
    colspan: number
    text: string
    page_idx?: number | null
    /** 为 null 时正文仍可用，但坐标不可用于版式还原。 */
    bbox?: [number, number, number, number] | null
    position_method?: 'pdf' | 'ocr' | string | null
    position_confidence?: 'high' | 'medium' | 'low' | string | null
    position_score?: number | null
    position_status?: 'positioned' | 'unpositioned' | string | null
    position_status_reason?: string | null
  }> | null
  table_cells_source?: 'estimated' | 'unpositioned' | string | null
  table_cells_confidence?: 'low' | string | null
  table_cells_layout_status?: 'unusable' | string | null
  table_cells_unpositioned_count?: number | null
  table_cells_unpositioned_nonempty_count?: number | null
  table_cells_status_reasons?: string[] | null
  table_cells_physical_row_limit?: number | null
  table_cells_visible_logical_count?: number | null
}

export interface FrontMatterDisplayGroup {
  id: string
  pageRole: string
  label: string
  children: string[]
  count: number
}

export type DisplayRoot = FrontMatterDisplayGroup | string

export interface DocBlockEdge {
  id: string
  from: string
  to: string
  kind: 'strong' | 'weak'
  label: string
  color: string
}

export interface DocBlocksGraph {
  nodes: DocBlockNode[]
  edges: DocBlockEdge[]
  stats?: {
    base_rows?: Record<string, any>[]
    derived_rows?: Record<string, any>[]
  }
}

export interface DocBlocksGraphState {
  activeNodeId: string | null
  expandedNodeIds: Set<string>
  expandedGraphNodeIds: Set<string>
  viewMode: 'tree' | 'graph'
  viewportState: {
    x: number
    y: number
    scale: number
  } | null
}

export interface PDFParsedWorkspaceEventMap {
  parse: [node: KnowledgeTreeNode]
  'query-structured': [itemType?: string, keyword?: string]
  'update-structured-node': [payload: StructuredNodeUpdatePayload]
  'toggle-visible': [node: KnowledgeTreeNode]
  'update:sidePanelOpen': [value: boolean]
}

export interface DocumentResponse {
  content: string
  storage: Record<string, any>
  mineru_blocks?: Record<string, any>[]
  middle_data?: Record<string, any> | null
  graph_data?: { nodes: Record<string, any>[]; edges: Record<string, any>[] } | null
  build_id?: string | null
}

export interface KnowledgeParseOptions {
  use_llm?: boolean
  llm_model?: string
}

export interface LlmConfigOption {
  name: string
  model: string
  configured: boolean
}

export interface KnowledgeEvalQuestion {
  question_id: string
  question: string
  task_type: string
  difficulty: string
  tags: string[]
  library_id?: string
  doc_ids?: string[]
  expected_route?: string
  dataset_id?: string
  dataset_title?: string
  gold_answer?: string
  thought_process?: string
}

export interface KnowledgeEvalDataset {
  dataset_id: string
  title: string
  description?: string
  schema_version?: string
  version?: string
  library_id?: string
  question_count: number
  visible_question_count: number
  sql_question_count: number
}

export interface KnowledgeEvalSummary {
  retrieval_score: number | null
  answer_health_score: number | null
  answer_correctness_score: number | null
  checked_answer_total: number
  overall_score: number
  text2sql_success_score: number | null
}

/** 统一描述知识问答/评测返回的引用记录，兼容新旧两套协议。 */
export interface KnowledgeCitationRecord {
  label?: string
  target_id?: string
  target_type?: string
  doc_id?: string
  doc_title?: string
  page_idx?: number
  page_label?: string
  section_path?: string
  snippet?: string
  content?: string
  content_type?: string
  score: number
  reference?: Partial<CitationReference> | null
  rich_media?: {
    table_html?: string
    math_content?: string
    image_path?: string
    image_paths?: string[]
    rich_media_order?: Array<{ type: 'image' | 'table' | 'math'; path?: string }>
    source_file_name?: string
  }
}

export interface KnowledgeEvalAnswerDetail {
  question_id: string
  question: string
  difficulty: string
  tags: string[]
  task_type?: string
  strategy?: string
  answer_non_empty?: number
  citation_hit?: number
  refusal_correct?: number
  answer_correct_checked?: boolean
  answer_correct?: number | null
  failed_correctness_checks?: Array<{
    type?: string
    keywords?: string[]
    check_type?: string
    keyword_results?: Array<{ keyword: string; normalized: string; found: boolean }>
  }>
  all_checks_detail?: Array<{
    type: string
    check_type: string
    passed: boolean
    keyword_results: Array<{ keyword: string; normalized: string; found: boolean }>
  }>
  answer?: string
  gold_answer?: string
  thought_process?: string
  citations?: KnowledgeCitationRecord[]
  retrieval_hit_at_5?: number | null
  retrieval_mrr?: number | null
  retrieval_evaluated?: boolean
  predicted_section_paths?: string[]
  retrieval_gold_section_paths?: string[]
  retrieval_gold_chunk_ids?: string[]
  retrieval_gold_doc_ids?: string[]
}

export interface KnowledgeEvalRunResponse {
  generated_at: string
  available_datasets?: KnowledgeEvalDataset[]
  selected_dataset?: KnowledgeEvalDataset | null
  questions: KnowledgeEvalQuestion[]
  report: {
    summary: KnowledgeEvalSummary
    answer: {
      total: number
      answer_non_empty_rate: number
      citation_hit_rate: number
      refusal_correct_rate: number
      correctness_checked_total: number
      answer_correctness_rate: number
      details: KnowledgeEvalAnswerDetail[]
    }
    retrieval: Record<string, any>
    text2sql: Record<string, any>
  }
}

export interface KnowledgeEvalQuestionsResponse {
  datasets?: KnowledgeEvalDataset[]
  selected_dataset?: KnowledgeEvalDataset | null
  questions: KnowledgeEvalQuestion[]
}

export interface PreviewIndexInteractionEventMap {
  toggle: [id: string]
  select: [id: string]
  'update-viewport': [state: { x: number; y: number; scale: number }]
}

/** 知识解析 API 接口，供 composable 依赖注入 */
export interface KnowledgeParseApi {
  getLlmConfigs: () => Promise<any>
  getParseTask: (taskId: string) => Promise<any>
}

/** 知识结构化索引 API 接口，供 composable 依赖注入 */
export interface KnowledgeStructuredApi {
  getStructuredStats: (docId: string) => Promise<any>
  getStructuredIndex: (docId: string, strategy: KnowledgeStrategy, itemType?: string, keyword?: string) => Promise<any>
  updateDocumentBlock: (libraryId: string, docId: string, payload: StructuredNodeUpdatePayload) => Promise<any>
  batchOperateDocumentBlocks: (libraryId: string, docId: string, payload: StructuredBatchOperationPayload) => Promise<any>
  undoLastDocumentBlockOperation: (libraryId: string, docId: string) => Promise<any>
}

/**
 * 知识库三栏工作台所需的完整 API 契约。
 * 任何 Vue3 项目实现该接口即可接入 KnowledgeParseWorkspace，
 * 组件内部不再 import 具体 API client。
 */
export interface KnowledgeApiPort extends KnowledgeParseApi, KnowledgeStructuredApi {
  getNodes: (libraryId?: string, visible?: boolean) => Promise<any>
  /** doc→library 所属库反查（树懒加载聚焦用；未实现时聚焦仅限已载库）。 */
  getNodeLibrary?: (nodeId: string) => Promise<{ node_id?: string; library_id?: string }>
  /** 全库标题搜索（树懒加载的远端搜索用；未实现时树内搜索仅限已载库）。 */
  searchNodes?: (q: string, limit?: number) => Promise<Array<{ id: string; title: string; type?: string; library_id?: string }>>
  createNode: (data: {
    title: string
    node_type: string
    library_id?: string
    parent_id?: string
    visible?: boolean
    sort_order?: number
  }) => Promise<any>
  updateNode: (nodeId: string, data: Record<string, any>) => Promise<any>
  softDeleteNode: (nodeId: string) => Promise<any>
  batchSoftDeleteNodes: (nodeIds: string[]) => Promise<{
    status: string
    deleted: number
    failed: Array<{ node_id: string; reason: string }>
  }>
  cancelParseTask: (taskId: string) => Promise<any>
  retryParseTask: (docId: string) => Promise<any>
  parseDocumentAsync: (
    libraryId: string,
    docId: string,
    filePath?: string,
    parseOptions?: KnowledgeParseOptions
  ) => Promise<any>
  uploadDocument: (libraryId: string, file: File, parentId?: string) => Promise<any>
  getDocument: (libraryId: string, docId: string) => Promise<any>
  getDocBlocksGraph: (libraryId: string, docId: string) => Promise<any>
  getGraphSnapshot: (params: {
    libraryId?: string
    docId?: string
    viewMode?: 'doc' | 'global'
  }) => Promise<any>
  buildGraphFromDoc: (
    libraryId: string,
    docId: string,
    enableLlmExtraction: boolean
  ) => Promise<any>
}
