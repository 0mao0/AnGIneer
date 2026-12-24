import { test } from 'node:test'
import assert from 'node:assert/strict'

import { buildMatchSegments, resolveHoverTipSegments, textItemsInRect } from '../src/utils/pdfSearch.ts'
import type { PageTextItem } from '../src/utils/pdfSearch'

const item = (text: string, left: number, top: number, width = 0.1, height = 0.02): PageTextItem => ({
  text,
  left,
  top,
  width,
  height,
})

test('textItemsInRect 只取与矩形相交的文本项并按行拼接', () => {
  const items = [
    item('第一行', 0.1, 0.1),
    item('第二行A', 0.1, 0.2),
    item('第二行B', 0.3, 0.2),
    item('框外', 0.8, 0.8),
  ]
  const text = textItemsInRect(items, { left: 0.05, top: 0.05, width: 0.6, height: 0.3 })
  assert.equal(text, '第一行\n第二行A第二行B')
})

test('textItemsInRect 空输入返回空串', () => {
  assert.equal(textItemsInRect([], { left: 0, top: 0, width: 1, height: 1 }), '')
})

test('buildMatchSegments 精确匹配加粗命中段', () => {
  const segs = buildMatchSegments('甲乙丙丁', '乙丙')
  assert.deepEqual(segs, [
    { text: '甲', hit: false },
    { text: '乙丙', hit: true },
    { text: '丁', hit: false },
  ])
})

test('buildMatchSegments 空白差异容错匹配', () => {
  const segs = buildMatchSegments('第一条 规定', '第一条规定')
  assert.ok(segs.some((s) => s.hit && s.text.includes('第一条')))
})

test('buildMatchSegments 无 matchText 时整段不加粗', () => {
  const segs = buildMatchSegments('全文', '')
  assert.deepEqual(segs, [{ text: '全文', hit: false }])
})

test('未传 matchText 时展示全文，已废弃的 excerpt 不再触发整段命中', () => {
  assert.deepEqual(
    resolveHoverTipSegments({ hoverText: '译文摘要全文', excerpt: '译文摘要全文' }),
    [{ text: '译文摘要全文', hit: false }],
  )
  assert.deepEqual(
    resolveHoverTipSegments({ text: '原文全文', excerpt: '原文全文' }),
    [{ text: '原文全文', hit: false }],
  )
})

test('hoverText 优先于 text，显式 matchText 只强调命中片段', () => {
  assert.deepEqual(
    resolveHoverTipSegments({
      hoverText: '第一条 规定期限为三十日',
      text: '这是旧原文',
      matchText: '三十日',
    }),
    [
      { text: '第一条 规定期限为', hit: false },
      { text: '三十日', hit: true },
    ],
  )
})

test('highlightHoverEmphasis=none 时保留全文但关闭关键词强调', () => {
  assert.deepEqual(
    resolveHoverTipSegments({ hoverText: '第一条 规定期限', matchText: '期限' }, '', 'none'),
    [{ text: '第一条 规定期限', hit: false }],
  )
})

test('旧 text + matchText 调用在默认 keyword 模式下仍强调命中词', () => {
  assert.deepEqual(
    resolveHoverTipSegments({ text: '原文期限条款', matchText: '期限' }),
    [
      { text: '原文', hit: false },
      { text: '期限', hit: true },
      { text: '条款', hit: false },
    ],
  )
})

test('未提供展示文本时继续使用 bbox 提取原文，且忽略 excerpt', () => {
  assert.deepEqual(
    resolveHoverTipSegments({ excerpt: '译文摘要' }, '从 PDF 提取的原文'),
    [{ text: '从 PDF 提取的原文', hit: false }],
  )
})

test('hoverText 仅含空白时回退到 text；两者都缺失且无命中词时返回空', () => {
  assert.deepEqual(
    resolveHoverTipSegments({ hoverText: '  \n', text: '备用原文' }),
    [{ text: '备用原文', hit: false }],
  )
  assert.deepEqual(resolveHoverTipSegments({}), [])
})

test('matchText 不充当展示全文，无 hoverText/text/提取原文时不显示浮框', () => {
  assert.deepEqual(resolveHoverTipSegments({ matchText: '仅用于强调的关键词' }), [])
  assert.deepEqual(
    resolveHoverTipSegments({ excerpt: '旧摘要', matchText: '仅用于强调的关键词' }, '', 'none'),
    [],
  )
})
