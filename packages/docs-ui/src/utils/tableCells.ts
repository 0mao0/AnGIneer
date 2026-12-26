import type { DocBlockNode } from '../types/knowledge'

/** 只有真正从 PDF 表线、转曲矢量格或 OCR 线盒定位到的规范单元格才参与交互。 */
export const POSITIONED_TABLE_CELL_SOURCES = new Set(['pdf', 'ocr', 'vector'])

export interface PositionedTableCell {
  index: number
  cell: NonNullable<DocBlockNode['table_cells']>[number]
  rect: [number, number, number, number]
}

export interface TableCellHighlight {
  id: string
  itemId: string
  page: number
  hasRect: true
  left: number
  top: number
  width: number
  height: number
  lineStart: null
  lineEnd: null
  type: 'table-cell'
  contdTargetId: null
  tableMergeId: null
  parentNodeId: string
  cellIndex: number
  text: string
  cellText: string
}

export const getTableCellId = (nodeId: string, cellIndex: number): string => (
  `table-cell:${nodeId}:${cellIndex}`
)

export const isTableCellHighlight = (
  item: { type?: string; parentNodeId?: string } | null | undefined
): item is { type: 'table-cell'; parentNodeId: string } => (
  item?.type === 'table-cell' && Boolean(item.parentNodeId)
)

/** 校验 [x0,y0,x1,y1] 归一化坐标；估算值、null、退化框绝不能当作真实版式坐标。 */
export const normalizeTableCellRect = (
  raw: unknown
): [number, number, number, number] | null => {
  if (!Array.isArray(raw) || raw.length < 4) return null
  if (!raw.slice(0, 4).every((value) => typeof value === 'number' && Number.isFinite(value))) return null
  const x0 = raw[0] as number
  const y0 = raw[1] as number
  const x1 = raw[2] as number
  const y1 = raw[3] as number
  if (x1 <= x0 || y1 <= y0) return null
  if (x0 < -1e-6 || y0 < -1e-6 || x1 > 1 + 1e-6 || y1 > 1 + 1e-6) return null
  return [Math.max(0, x0), Math.max(0, y0), Math.min(1, x1), Math.min(1, y1)]
}

export const isPositionedTableCellSource = (
  node: Pick<DocBlockNode, 'table_cells_source'> | null | undefined
): boolean => Boolean(node?.table_cells_source && POSITIONED_TABLE_CELL_SOURCES.has(node.table_cells_source))

/**
 * 返回规范表内真正具备可信 bbox 的格及其稳定下标。
 * `estimated`（旧版估算）和 `unpositioned` 永不返回，HTML 文本照常由规范表展示。
 */
export const getPositionedTableCells = (
  node: Pick<DocBlockNode, 'id' | 'table_cells' | 'table_cells_source'> | null | undefined
): PositionedTableCell[] => {
  if (!node || !String(node.id || '').trim() || !isPositionedTableCellSource(node)) return []
  if (!Array.isArray(node.table_cells)) return []
  const result: PositionedTableCell[] = []
  node.table_cells.forEach((cell, index) => {
    const rect = normalizeTableCellRect(cell?.bbox)
    if (rect) result.push({ index, cell, rect })
  })
  return result
}

/**
 * 由规范节点的 table_cells 直接生成 PDF 高亮，不再生成任何 OCR 专用表格内容。
 * itemId 与树内对应 td/th 的 data-table-cell-id 完全一致。
 */
export const buildNodeTableCellHighlights = (
  node: Pick<DocBlockNode, 'id' | 'page_idx' | 'table_cells' | 'table_cells_source'> | null | undefined
): TableCellHighlight[] => {
  if (!node) return []
  const nodeId = String(node.id || '')
  const result: TableCellHighlight[] = []
  for (const { index, cell, rect } of getPositionedTableCells(node)) {
    const cellPage = Number(cell.page_idx)
    const nodePage = Number(node.page_idx)
    const pageIdx = Number.isInteger(cellPage) && cellPage >= 0
      ? cellPage
      : (Number.isInteger(nodePage) && nodePage >= 0 ? nodePage : -1)
    if (pageIdx < 0) continue
    const id = getTableCellId(nodeId, index)
    const text = String(cell.text || '')
    const [x0, y0, x1, y1] = rect
    result.push({
      id,
      itemId: id,
      page: pageIdx + 1,
      hasRect: true,
      left: x0,
      top: y0,
      width: x1 - x0,
      height: y1 - y0,
      lineStart: null,
      lineEnd: null,
      type: 'table-cell',
      contdTargetId: null,
      tableMergeId: null,
      parentNodeId: nodeId,
      cellIndex: index,
      text,
      cellText: text
    })
  }
  return result
}

const TABLE_CELL_SELECTOR = '[data-table-cell-id]'

/**
 * 在已经渲染的规范表格 DOM 上绑定稳定格 ID；不替换 HTML，不改内容，不猜测对应关系。
 * DOM 逻辑单元格数必须与规范化 table_cells 严格相等，否则整张表保持只读。
 */
export const decorateCanonicalTableCells = (
  root: ParentNode,
  nodeMap: Map<string, DocBlockNode>,
  activeCellId?: string | null
): void => {
  const rows = Array.from(root.querySelectorAll<HTMLElement>('.tree-flat-row[data-row-id]'))
  for (const row of rows) {
    const nodeId = String(row.dataset.rowId || '')
    const node = nodeMap.get(nodeId)
    if (!node || node.block_type !== 'table') continue
    const tableElements = Array.from(row.querySelectorAll<HTMLTableElement>('.tree-inline-media table'))
    const cells = Array.isArray(node.table_cells) ? node.table_cells : []
    if (tableElements.length !== 1 || !cells.length) continue
    const cellElements = Array.from(tableElements[0].querySelectorAll<HTMLTableCellElement>('th, td'))
    if (cellElements.length !== cells.length) continue
    const positioned = isPositionedTableCellSource(node)
    for (let cellIndex = 0; cellIndex < cellElements.length; cellIndex += 1) {
      const cellElement = cellElements[cellIndex]
      cellElement.classList.add('doc-table-cell')
      cellElement.classList.remove('is-active', 'is-positionable')
      cellElement.removeAttribute('data-table-cell-id')
      cellElement.removeAttribute('tabindex')
      cellElement.removeAttribute('aria-current')
      if (!positioned) continue
      const cell = cells[cellIndex]
      if (!normalizeTableCellRect(cell?.bbox)) continue
      const id = getTableCellId(nodeId, cellIndex)
      cellElement.classList.add('is-positionable')
      cellElement.dataset.tableCellId = id
      cellElement.tabIndex = 0
      if (activeCellId === id) {
        cellElement.classList.add('is-active')
        cellElement.setAttribute('aria-current', 'true')
      }
    }
  }
}

/** 仅切换树内已定位格的激活态，不重绘表格、不移动滚动位置。 */
export const syncActiveTableCellClass = (
  root: ParentNode,
  activeCellId?: string | null
): void => {
  for (const cell of Array.from(root.querySelectorAll<HTMLElement>(TABLE_CELL_SELECTOR))) {
    const active = Boolean(activeCellId) && cell.dataset.tableCellId === activeCellId
    cell.classList.toggle('is-active', active)
    if (active) {
      cell.setAttribute('aria-current', 'true')
    } else {
      cell.removeAttribute('aria-current')
    }
  }
}
