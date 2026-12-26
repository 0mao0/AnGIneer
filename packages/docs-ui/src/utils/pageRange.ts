/** 归一化 pdfPageRange：去重、升序、过滤 1..total 之外的页码；
 *  undefined/空数组/全部越界时退化为整篇 [1..total]。 */
export function normalizePageRange(range: number[] | undefined, total: number): number[] {
  const count = Math.max(1, Math.floor(total) || 1)
  if (!Array.isArray(range) || range.length === 0) {
    return Array.from({ length: count }, (_, i) => i + 1)
  }
  const set = new Set<number>()
  for (const raw of range) {
    const page = Math.floor(raw)
    if (Number.isFinite(page) && page >= 1 && page <= count) set.add(page)
  }
  if (set.size === 0) {
    return Array.from({ length: count }, (_, i) => i + 1)
  }
  return [...set].sort((a, b) => a - b)
}

/** 将任意页码吸附到最近子集页；距离相等取较小页；空数组返回 1。 */
export function clampPageToRange(page: number, range: number[]): number {
  const list = Array.isArray(range) ? range : []
  if (!list.length) return 1
  const value = Math.round(Number(page))
  if (!Number.isFinite(value)) return list[0]
  if (value <= list[0]) return list[0]
  if (value >= list[list.length - 1]) return list[list.length - 1]
  let best = list[0]
  let bestDist = Number.POSITIVE_INFINITY
  for (const candidate of list) {
    const dist = Math.abs(candidate - value)
    if (dist < bestDist || (dist === bestDist && candidate < best)) {
      bestDist = dist
      best = candidate
    }
  }
  return best
}

/** 尚无任何实测时的初次估算下界；不是已经测得的短页的下限。 */
export const PDF_MIN_ESTIMATED_PAGE_HEIGHT = 400
export const PDF_MAX_ESTIMATED_PAGE_HEIGHT = 6000
export const PDF_VERTICAL_PADDING = 24
export const PDF_PAGE_GAP = 16

/** canvas 的 CSS 高 → 虚拟布局里的页包装高；真实页面不被估算下界或额外留白抬高。 */
export function measuredPageWrapperHeight(cssHeight: number): number {
  const height = Number(cssHeight)
  if (!Number.isFinite(height) || height <= 0) return 0
  return Math.max(1, Math.round(height))
}

/**
 * 已知页高随比例变化时的预测。真实页盒与 canvas 同高，
 * 这样宽→窄不会残留旧比例的高度，也不会把真实短页抬回 MIN_PAGE_HEIGHT。
 */
export function scalePdfPageHeights(
  pageHeights: Record<number, number>,
  scaleRatio: number,
): Record<number, number> {
  const ratio = Number(scaleRatio)
  if (!Number.isFinite(ratio) || ratio <= 0) return { ...pageHeights }
  const scaled: Record<number, number> = {}
  for (const [key, rawHeight] of Object.entries(pageHeights || {})) {
    const page = Number(key)
    const height = Number(rawHeight)
    if (!Number.isFinite(page) || !Number.isFinite(height) || height <= 0) continue
    // 预测值保留小数：连续缩放/往返时不能被每一步的取整误差累积成整页空白。
    // 实际渲染完成后的测量值仍按真实 canvas 像素重写该页。
    scaled[page] = Math.max(1, height * ratio)
  }
  return scaled
}

/** 与 PDF_Viewer 虚拟滚动相同的累加规则，供缩放/重测后的同步路径共用。 */
export function computePdfPageLayout(
  pageHeights: Record<number, number>,
  pages: number[],
  estimatedPageHeight: number,
): { topByPage: number[]; totalHeight: number } {
  const topByPage: number[] = []
  const fallback = Number.isFinite(estimatedPageHeight) && estimatedPageHeight > 0
    ? estimatedPageHeight
    : PDF_MIN_ESTIMATED_PAGE_HEIGHT
  let cursor = PDF_VERTICAL_PADDING
  for (let index = 0; index < pages.length; index += 1) {
    const page = pages[index]
    topByPage[page] = cursor
    const height = Number(pageHeights?.[page])
    cursor += Number.isFinite(height) && height > 0 ? height : fallback
    if (index !== pages.length - 1) cursor += PDF_PAGE_GAP
  }
  return { topByPage, totalHeight: Math.max(1, cursor + PDF_VERTICAL_PADDING) }
}

/** 异步渲染完成时，只有渲染所用的比例仍是当前比例，才允许提交 canvas/实测。 */
export function isRenderedScaleCurrent(renderScale: number, currentScale: number): boolean {
  return Number.isFinite(renderScale) && Number.isFinite(currentScale) && Math.abs(renderScale - currentScale) < 0.001
}

/**
 * 用 pdf.js 预取的真实页高（scale=1 的 viewport 高度）生成虚拟滚动布局的种子高度：
 * 每页高度 = 真实高度 * scale + 页面容器上下留白（与运行时测量口径一致），
 * 估算高度取平均值。这样 topByPage 从头就是精确值，跳页/bbox 定位不再依赖估算收敛。
 */
export function computeSeededPageHeights(
  rawHeights: number[],
  scale: number,
): { pageHeights: Record<number, number>; estimated: number } {
  const pageHeights: Record<number, number> = {}
  const s = Number(scale) || 1
  const values = (rawHeights || [])
    .map((h) => Number(h) || 0)
    .filter((h) => h > 0)
  if (!values.length) return { pageHeights, estimated: 0 }
  values.forEach((h, idx) => {
    pageHeights[idx + 1] = measuredPageWrapperHeight(h * s)
  })
  const avgRaw = values.reduce((sum, h) => sum + h, 0) / values.length
  const estimated = Math.max(1, Math.min(PDF_MAX_ESTIMATED_PAGE_HEIGHT, Math.round(avgRaw * s)))
  return { pageHeights, estimated }
}
