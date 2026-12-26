import { test } from 'node:test'
import assert from 'node:assert/strict'

import {
  computePdfPageLayout,
  computeSeededPageHeights,
  isRenderedScaleCurrent,
  measuredPageWrapperHeight,
  scalePdfPageHeights,
} from '../src/utils/pageRange.ts'

const RAW_HEIGHT = 1000
const RAW_WIDTH = 600
const PAGES = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]

function fitScale(containerWidth: number) {
  return Math.max(0.1, Math.min(5, Number(((containerWidth - 24) / RAW_WIDTH).toFixed(2))))
}

function actualWrapperHeight(scale: number) {
  return measuredPageWrapperHeight(RAW_HEIGHT * scale)
}

function measureAllPages(heights: Record<number, number>, scale: number) {
  for (const page of PAGES) heights[page] = actualWrapperHeight(scale)
  return heights
}

/** 与 PDF_Viewer 的适应宽度缩放走同一组纯函数，模拟页面从一次稳定尺寸切到另一次。 */
function resizeFromMeasured(
  heights: Record<number, number>,
  previousScale: number,
  nextScale: number,
) {
  return measureAllPages(
    scalePdfPageHeights(heights, nextScale / previousScale),
    nextScale,
  )
}

function assertDesignSpacing(heights: Record<number, number>, scale: number) {
  const layout = computePdfPageLayout(heights, PAGES, actualWrapperHeight(scale))
  for (let i = 1; i < PAGES.length; i++) {
    const previous = PAGES[i - 1]
    const current = PAGES[i]
    assert.ok(
      Math.abs(layout.topByPage[current] - layout.topByPage[previous] - heights[previous] - 16) < 1e-6,
      `第 ${previous}→${current} 页起点差应等于该页高 + 16px`,
    )
  }
  const sumHeights = PAGES.reduce((sum, page) => sum + heights[page], 0)
  assert.ok(
    Math.abs(layout.totalHeight - (24 + sumHeights + (PAGES.length - 1) * 16 + 24)) < 1e-6,
  )
  assert.equal(layout.topByPage[1], 24)
}

test('真实短页不被 MIN_PAGE_HEIGHT=400 抬高：初稿种子、缩放预测和实测同口径', () => {
  const narrowScale = 0.32
  const seeded = computeSeededPageHeights(Array(PAGES.length).fill(RAW_HEIGHT), narrowScale)
  assert.equal(actualWrapperHeight(narrowScale), 320)
  for (const page of PAGES) assert.equal(seeded.pageHeights[page], 320)
  // 有真实页高种子时估算也直接来自真实几何；400 只在完全没有有效估算时兜底。
  assert.equal(seeded.estimated, 320)

  const measured = measureAllPages({}, narrowScale)
  assert.equal(measured[1], 320)
  assertDesignSpacing(measured, narrowScale)
})

test('宽容器切到窄容器：已有实测高度按真实几何缩小，页间距不含 96px 假空白', () => {
  const wideScale = fitScale(1000)
  const narrowScale = fitScale(220)
  const seeded = computeSeededPageHeights(Array(PAGES.length).fill(RAW_HEIGHT), wideScale)
  const wideMeasured = measureAllPages({}, wideScale)
  assert.deepEqual(wideMeasured, seeded.pageHeights)
  assertDesignSpacing(wideMeasured, wideScale)

  const narrow = resizeFromMeasured(wideMeasured, wideScale, narrowScale)
  assert.equal(actualWrapperHeight(narrowScale), 330)
  for (const page of PAGES) assert.equal(narrow[page], 330)
  assert.ok(330 < 400, '缩放预测不应再把 330px canvas 抬到 MIN_PAGE_HEIGHT=400')
  assertDesignSpacing(narrow, narrowScale)
})

test('窄容器恢复到宽容器：连续往返不会残留窄态高度或把小页垫高', () => {
  const wideScale = fitScale(1000)
  const narrowScale = fitScale(220)
  let heights = measureAllPages({}, wideScale)
  heights = resizeFromMeasured(heights, wideScale, narrowScale)
  heights = resizeFromMeasured(heights, narrowScale, wideScale)
  for (const page of PAGES) assert.equal(heights[page], actualWrapperHeight(wideScale))
  assertDesignSpacing(heights, wideScale)
  heights = resizeFromMeasured(heights, wideScale, narrowScale)
  for (const page of PAGES) assert.equal(heights[page], actualWrapperHeight(narrowScale))
  assertDesignSpacing(heights, narrowScale)
})

test('连续缩放：每步预测与最终重测靠近真实 canvas 高度，不累计 MIN_PAGE_HEIGHT 罚高', () => {
  let scale = 1.6
  let heights = measureAllPages({}, scale)
  const scales = [1.5, 1.4, 1.3, 1.2, 1.1, 1.0, 0.9, 0.8, 0.7, 0.6, 0.7, 0.8, 0.9, 1.0, 1.1, 1.2]
  for (const nextScale of scales) {
    heights = scalePdfPageHeights(heights, nextScale / scale)
    const expected = actualWrapperHeight(nextScale)
    for (const page of PAGES) {
      assert.ok(
        Math.abs(heights[page] - expected) <= 1,
        `缩放 ${scale}→${nextScale} 第 ${page} 页预测 ${heights[page]} 应≈${expected}`,
      )
    }
    assertDesignSpacing(heights, nextScale)
    scale = nextScale
    heights = measureAllPages(heights, scale)
  }
})

test('侧栏开合：右栏可用宽度变化视为容器缩放，宽度恢复后高度与间距恢复', () => {
  const fullWidth = 920
  const withSidePanel = 220
  const scaleFull = fitScale(fullWidth)
  const scaleWithPanel = fitScale(withSidePanel)
  let heights = measureAllPages({}, scaleFull)
  heights = resizeFromMeasured(heights, scaleFull, scaleWithPanel)
  assertDesignSpacing(heights, scaleWithPanel)
  heights = resizeFromMeasured(heights, scaleWithPanel, scaleFull)
  assertDesignSpacing(heights, scaleFull)
})

test('较早比例的异步渲染结果不能回写当前布局', () => {
  assert.equal(isRenderedScaleCurrent(0.8, 0.8), true)
  assert.equal(isRenderedScaleCurrent(0.8, 0.8 + 0.0005), true)
  assert.equal(isRenderedScaleCurrent(0.8, 0.9), false)
  assert.equal(isRenderedScaleCurrent(1.25, 0.62), false)
})

test('页起点与虚拟总高按真实页高计算，未测量页才回退估算值', () => {
  const layout = computePdfPageLayout({ 1: 332, 3: 510 }, [1, 2, 3], 400)
  assert.deepEqual(layout.topByPage.slice(1, 4), [24, 372, 788])
  assert.equal(layout.totalHeight, 24 + 332 + 16 + 400 + 16 + 510 + 24)
})
