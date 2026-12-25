import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

import {
  buildNodeTableCellHighlights,
  getPositionedTableCells,
  getTableCellId,
  isTableCellHighlight,
  normalizeTableCellRect
} from '../src/utils/tableCells.ts'
import { collectGroupHighlightIds } from '../src/utils/highlightGroup.ts'

const cells = [
  { row: 0, col: 0, rowspan: 1, colspan: 1, page_idx: 4, bbox: [0.1, 0.2, 0.5, 0.3], text: 'A' },
  { row: 0, col: 1, rowspan: 1, colspan: 1, page_idx: 4, bbox: null, text: 'B' },
  { row: 1, col: 0, rowspan: 1, colspan: 1, page_idx: 4, bbox: [0.5, 0.4, 0.1, 0.3], text: 'C' }
]

test('canonical PDF/OCR cells map to stable highlights without fabricating coordinates', () => {
  const pdfNode = { id: 'table-1', page_idx: 3, table_cells_source: 'pdf', table_cells: cells }
  const highlights = buildNodeTableCellHighlights(pdfNode)
  assert.equal(highlights.length, 1)
  assert.deepEqual(highlights[0], {
    id: getTableCellId('table-1', 0),
    itemId: 'table-cell:table-1:0',
    page: 5,
    hasRect: true,
    left: 0.1,
    top: 0.2,
    width: 0.4,
    height: 0.3 - 0.2,
    lineStart: null,
    lineEnd: null,
    type: 'table-cell',
    contdTargetId: null,
    tableMergeId: null,
    parentNodeId: 'table-1',
    cellIndex: 0,
    text: 'A',
    cellText: 'A'
  })
  assert.deepEqual(
    getPositionedTableCells({ id: 'table-1', table_cells_source: 'ocr', table_cells: cells }).map(cell => cell.index),
    [0]
  )
})

test('estimated and unpositioned cells never become interactive highlights', () => {
  for (const source of ['estimated', 'unpositioned', null, undefined]) {
    assert.deepEqual(buildNodeTableCellHighlights({
      id: 'table-1',
      page_idx: 3,
      table_cells_source: source,
      table_cells: [cells[0]]
    }), [])
  }
  assert.deepEqual(normalizeTableCellRect([0, 0, 1, 1]), [0, 0, 1, 1])
  for (const invalid of [null, [0.2, 0.2, 0.2, 0.3], [0.1, 0.1, 1.1, 0.3], [0.3, 0.1, 0.1, 0.2]]) {
    assert.equal(normalizeTableCellRect(invalid), null)
  }
})

test('a table-cell primary highlight is isolated from the parent table and section', () => {
  const highlights = [
    { id: 'table-whole', itemId: 'table-1', type: 'table' },
    { id: 'cell-a', itemId: 'table-cell:table-1:0', type: 'table-cell', parentNodeId: 'table-1' },
    { id: 'cell-b', itemId: 'table-cell:table-1:1', type: 'table-cell', parentNodeId: 'table-1' },
    { id: 'title-whole', itemId: 'title-1', type: 'title' }
  ]
  const nodes = [
    { id: 'title-1', block_type: 'title' },
    { id: 'table-1', block_type: 'table', parent_uid: 'title-1' }
  ]
  assert.deepEqual(collectGroupHighlightIds(highlights, nodes, 'table-1', 'cell-a', true), ['cell-a'])
  assert.equal(isTableCellHighlight(highlights[1]), true)
  assert.equal(isTableCellHighlight(highlights[0]), false)
})

test('table-cell highlight builder and types are reachable from the public utils barrel', () => {
  const barrel = readFileSync(new URL('../src/utils/index.ts', import.meta.url), 'utf8')
  assert.match(barrel, /export \* from '\.\/tableCells'/)
})
