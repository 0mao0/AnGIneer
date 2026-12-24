import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { test } from 'node:test'
import { createSSRApp, h } from 'vue'
import { renderToString } from 'vue/server-renderer'
import { compileStyleAsync, parse } from 'vue/compiler-sfc'
import vue from '@vitejs/plugin-vue'
import { createServer } from 'vite'

const viewerFile = fileURLToPath(new URL('../src/components/common/viewers/PDF_Viewer.vue', import.meta.url))
const source = readFileSync(viewerFile, 'utf8')
const { descriptor, errors: parseErrors } = parse(source, { filename: viewerFile })
assert.deepEqual(parseErrors, [])
const styleSource = descriptor.styles.find((style) => style.lang === 'less')?.content
assert.ok(styleSource, 'PDF_Viewer.vue 应包含 less 样式块')
const compiledStyle = await compileStyleAsync({
  source: styleSource,
  filename: viewerFile,
  id: 'data-v-contract',
  scoped: true,
  preprocessLang: 'less',
})
assert.deepEqual(compiledStyle.errors, [])
const css = compiledStyle.code.replace(/\/\*[\s\S]*?\*\//g, '')

const rules = [...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)].map((match) => ({
  selector: match[1]
    .replaceAll('[data-v-contract]', '')
    .replace(/\s+/g, ' ')
    .trim(),
  body: match[2].trim(),
}))

function declarations(selector) {
  const rule = rules.find((candidate) => candidate.selector === selector)
  assert.ok(rule, `缺少 CSS 规则 ${selector}`)
  return Object.fromEntries(
    rule.body
      .split(';')
      .map((part) => part.trim())
      .filter(Boolean)
      .map((part) => {
        const colon = part.indexOf(':')
        return [part.slice(0, colon).trim(), part.slice(colon + 1).trim()]
      }),
  )
}

function customProperties(selector) {
  return Object.fromEntries(
    Object.entries(declarations(selector)).filter(([name]) => name.startsWith('--')),
  )
}

function blockAt(startIndex) {
  const open = css.indexOf('{', startIndex)
  assert.ok(open >= 0, '找不到 CSS 块起始位置')
  let depth = 0
  for (let index = open; index < css.length; index++) {
    if (css[index] === '{') depth++
    if (css[index] === '}') depth--
    if (depth === 0) return css.slice(open + 1, index)
  }
  throw new Error('CSS 块括号不平衡')
}

function themeCustomProperties(scopeSelector, within = css, from = 0) {
  const start = within.indexOf(`${scopeSelector}[data-v-contract]`, from)
  assert.ok(start >= 0, `找不到主题作用域 ${scopeSelector}`)
  const body = blockAt(start)
  return Object.fromEntries(
    [...body.matchAll(/(--[\w-]+)\s*:\s*([^;]+);/g)].map((match) => [match[1], match[2].trim()]),
  )
}

const baseTheme = themeCustomProperties('.pdf-viewer-shell')
const darkMedia = css.indexOf('@media (prefers-color-scheme: dark)')
assert.ok(darkMedia >= 0, '缺少系统暗色主题')
const darkModeRule = css.indexOf('.pdf-viewer-shell.dark-mode[data-v-contract]')
assert.ok(darkModeRule >= 0, '缺少显式暗色主题作用域')
const darkTheme = themeCustomProperties('.pdf-viewer-shell', css, darkMedia)
const explicitDarkTheme = themeCustomProperties('.pdf-viewer-shell.dark-mode')
const explicitLightTheme = themeCustomProperties('.pdf-viewer-shell.light-mode')

function hexToRgb(hex) {
  const value = hex.replace('#', '')
  const expanded = value.length === 3 ? value.split('').map((char) => char + char).join('') : value
  return [0, 2, 4].map((offset) => parseInt(expanded.slice(offset, offset + 2), 16))
}

function composite(foreground, background) {
  const [r, g, b, a = 1] = foreground
  return [
    r * a + background[0] * (1 - a),
    g * a + background[1] * (1 - a),
    b * a + background[2] * (1 - a),
  ]
}

function parseColor(value) {
  const hex = value.match(/^#([0-9a-f]{3}|[0-9a-f]{6})$/i)
  if (hex) return [...hexToRgb(value), 1]
  const rgba = value.match(/^rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)(?:\s*,\s*([\d.]+))?\s*\)$/i)
  if (rgba) return [Number(rgba[1]), Number(rgba[2]), Number(rgba[3]), rgba[4] === undefined ? 1 : Number(rgba[4])]
  throw new Error(`无法解析测试颜色 ${value}`)
}

function luminance([r, g, b]) {
  const channels = [r, g, b].map((channel) => {
    const value = channel / 255
    return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4
  })
  return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]
}

function contrast(foreground, background) {
  const foregroundLuminance = luminance(composite(parseColor(foreground), parseColor(background)))
  const backgroundLuminance = luminance(parseColor(background))
  return (Math.max(foregroundLuminance, backgroundLuminance) + 0.05)
    / (Math.min(foregroundLuminance, backgroundLuminance) + 0.05)
}

const server = await createServer({
  root: fileURLToPath(new URL('../', import.meta.url)),
  plugins: [vue()],
  resolve: {
    alias: [
      {
        find: /^pdfjs-dist$/,
        replacement: fileURLToPath(new URL('./fixtures/pdfjs-ssr-stub.mjs', import.meta.url)),
      },
    ],
  },
  server: { middlewareMode: true },
  appType: 'custom',
  logLevel: 'silent',
})

const baseProps = {
  node: { status: 'completed', filePath: '/tmp/spec.pdf' },
  isPdf: true,
  isOffice: false,
  isImage: false,
  isText: false,
  // SSR 只验证标题栏/主题结构；空文档源会跳过仅浏览器需要的异步加载与 requestAnimationFrame。
  pdfViewerUrl: '',
  fileUrl: '',
  textContent: '',
  currentPdfPage: 1,
  highlights: [],
  activeHighlightId: null,
  textScrollPercent: 0,
}

try {
  const { default: PDFViewer } = await server.ssrLoadModule('/src/components/common/viewers/PDF_Viewer.vue')
  const renderViewer = async (props = {}, slots = {}) => renderToString(createSSRApp({
    render: () => h(PDFViewer, { ...baseProps, ...props }, slots),
  }))
  const titleChunk = (html) => {
    const start = html.indexOf('class="pane-title pane-title-with-actions"')
    assert.ok(start >= 0, '标题栏未渲染')
    const end = html.indexOf('pane-title-right', start)
    return html.slice(start, end)
  }
  const docName = (chunk) => chunk.match(/class="pane-title-doc-name"[^>]*>([^<]*)</)?.[1]
  const hasClasses = (chunk, ...classNames) => classNames.every((className) => (
    new RegExp(`<span[^>]*class="[^"]*\\b${className}\\b[^"]*"[^>]*>`).test(chunk)
  ))

  test('标题栏默认兼容：不传 title 时显示内置「原文」中性徽标', async () => {
    const chunk = titleChunk(await renderViewer())
    assert.ok(hasClasses(chunk, 'pane-title-prefix', 'pane-title-prefix--neutral'))
    assert.match(chunk, />原文</)
    assert.equal(docName(chunk), undefined)
  })

  test('只传 title 时保持仅显示文件名，不出现内置徽标', async () => {
    const chunk = titleChunk(await renderViewer({ title: '旧调用文件名.pdf' }))
    assert.equal(docName(chunk), '旧调用文件名.pdf')
    assert.doesNotMatch(chunk, /<span[^>]*class="pane-title-prefix(?:\s|")/)
  })

  test('titlePrefix 与 title 同行依次渲染，语义色调生成对应修饰类', async () => {
    const chunk = titleChunk(await renderViewer({
      title: '这是一份很长的译文文件名-需要省略号截断-2026.pdf',
      titlePrefix: '译文',
      titlePrefixTone: 'info',
    }))
    assert.ok(hasClasses(chunk, 'pane-title-prefix', 'pane-title-prefix--info'))
    assert.match(chunk, />译文</)
    assert.equal(docName(chunk), '这是一份很长的译文文件名-需要省略号截断-2026.pdf')
    assert.ok(chunk.indexOf('pane-title-prefix--info') < chunk.indexOf('pane-title-doc-name'))
    assert.ok(chunk.indexOf('</span>', chunk.indexOf('pane-title-prefix--info')) < chunk.indexOf('pane-title-doc-name'))
  })

  test('title-prefix 作用域插槽可自定义内容并拿到文本与色调', async () => {
    const html = await renderViewer(
      { title: '原文.pdf', titlePrefix: '原文', titlePrefixTone: 'warning' },
      { 'title-prefix': (slotProps) => h('em', { 'data-tone': slotProps.tone }, `徽标:${slotProps.text}`) },
    )
    const chunk = titleChunk(html)
    assert.match(chunk, /<em data-tone="warning"[^>]*>徽标:原文<\/em>/)
    assert.equal(docName(chunk), '原文.pdf')
  })

  test('空 titlePrefix 不生成空徽标；省略 titlePrefix 时插槽仍收到回退文本', async () => {
    const explicitEmpty = titleChunk(await renderViewer({ title: '文件名.pdf', titlePrefix: '' }))
    assert.doesNotMatch(explicitEmpty, /<span[^>]*class="pane-title-prefix(?:\s|")/)
    assert.equal(docName(explicitEmpty), '文件名.pdf')

    const slotOnly = titleChunk(await renderViewer(
      { title: '文件名.pdf' },
      { 'title-prefix': (slotProps) => h('i', { 'data-tone': slotProps.tone }, `前缀:[${slotProps.text}]`) },
    ))
    assert.match(slotOnly, /<i data-tone="neutral"[^>]*>前缀:\[\]<\/i>/)
    assert.equal(docName(slotOnly), '文件名.pdf')
  })

  test('标题与工具栏布局：徽标不收缩，文件名可收缩省略，工具栏保留空间', () => {
    const main = declarations('.pane-title-main')
    assert.match(main['min-width'], /^0/)
    assert.match(main.overflow, /hidden/)
    const wrap = declarations('.pane-title-prefix-wrap')
    assert.match(wrap['min-width'], /^0/)
    assert.match(wrap.overflow, /hidden/)
    const prefix = declarations('.pane-title-prefix')
    assert.match(prefix.flex, /^0\s+0\s+auto/)
    assert.match(prefix['white-space'], /nowrap/)
    const name = declarations('.pane-title-doc-name')
    assert.match(name['min-width'], /^0/)
    assert.match(name.flex, /^0\s+1\s+auto/)
    assert.match(name.overflow, /hidden/)
    assert.match(name['text-overflow'], /ellipsis/)
    assert.match(name['white-space'], /nowrap/)
    assert.match(declarations('.pane-title-right').flex, /^0\s+0\s+auto/)
  })

  test('悬停提示的公开 CSS 变量：提示框、命中文字与高亮框 active/hover', () => {
    const tip = declarations('.pdf-hover-tip')
    assert.match(tip.background, /var\(--dp-hover-tip-bg,/)
    assert.match(tip.color, /var\(--dp-hover-tip-color,/)
    assert.match(tip.border, /var\(--dp-hover-tip-border,/)
    assert.match(tip['box-shadow'], /var\(--dp-hover-tip-shadow,/)
    const match = declarations('.pdf-hover-tip__match')
    assert.match(match.color, /var\(--dp-hover-tip-match-color,/)
    assert.match(match.background, /var\(--dp-hover-tip-match-bg,/)
    assert.match(match['font-weight'], /var\(--dp-hover-tip-match-font-weight,/)

    const baseBox = declarations('.pdf-highlight-box')
    assert.match(baseBox.border, /var\(--dp-highlight-border,/)
    assert.match(baseBox.background, /var\(--dp-highlight-bg,/)
    assert.match(baseBox['box-shadow'], /var\(--dp-highlight-shadow,/)
    const active = declarations('.pdf-highlight-box.active')
    assert.match(active['border-color'], /var\(--dp-highlight-active-border,/)
    assert.match(active.background, /var\(--dp-highlight-active-bg,/)
    const hover = declarations('.pdf-highlight-box.hover-primary')
    assert.match(hover['border-color'], /var\(--dp-highlight-hover-border,/)
    assert.match(hover.background, /var\(--dp-highlight-hover-bg,/)
    const linked = declarations('.pdf-highlight-box.hover-linked')
    assert.match(linked['border-color'], /var\(--dp-highlight-hover-linked-border,/)
    assert.match(linked.background, /var\(--dp-highlight-hover-linked-bg,/)
  })

  test('标题前缀走主题 token，暗色/亮色作用域都有完整默认值', () => {
    assert.notDeepEqual(baseTheme, darkTheme)
    assert.notDeepEqual(darkTheme, explicitLightTheme)
    for (const theme of [baseTheme, darkTheme, explicitDarkTheme, explicitLightTheme]) {
      assert.equal(
        Object.keys(theme).some((name) => /^--dp-(hover-tip|title-prefix)/.test(name)),
        false,
        '内部默认值不应写成公开变量，避免覆盖宿主在祖先或实例上设置的定制值',
      )
      assert.ok(theme['--_dp-title-prefix-neutral-default-color'])
      for (const tone of ['neutral', 'info', 'success', 'warning', 'danger']) {
        for (const property of ['color', 'bg', 'border']) {
          assert.ok(theme[`--_dp-title-prefix-${tone}-default-${property}`], `主题缺少 ${tone}.${property}`)
        }
      }
    }
    const prefixRule = declarations('.pane-title-prefix--info')
    assert.match(prefixRule['--_dp-title-prefix-active-color'], /var\(--dp-title-prefix-info-color,.*var\(--dp-title-prefix-color,/)
    assert.match(prefixRule['--_dp-title-prefix-active-bg'], /var\(--dp-title-prefix-info-bg,.*var\(--dp-title-prefix-bg,/)
    assert.match(prefixRule['--_dp-title-prefix-active-border'], /var\(--dp-title-prefix-info-border,.*var\(--dp-title-prefix-border,/)
    const prefix = declarations('.pane-title-prefix')
    assert.match(prefix.color, /var\(--_dp-title-prefix-active-color,/)
    assert.match(prefix['background-color'], /var\(--_dp-title-prefix-active-bg,/)
    assert.match(prefix['border-color'], /var\(--_dp-title-prefix-active-border,/)
  })

  test('悬停命中色在亮色/暗色下均满足小字号 AA（≥4.5:1）', () => {
    assertsThemeContrast(baseTheme, '亮色')
    assertsThemeContrast(darkTheme, '系统暗色')
    assertsThemeContrast(explicitDarkTheme, '显式暗色')
    assertsThemeContrast(explicitLightTheme, '显式亮色')
    assert.notEqual(baseTheme['--_dp-hover-tip-match-default-color'], '#d4380d')
  })

  test('所有标题徽标语义色调在亮色/暗色下满足 AA（≥4.5:1）', () => {
    for (const [label, theme] of [
      ['亮色', baseTheme],
      ['系统暗色', darkTheme],
      ['显式暗色', explicitDarkTheme],
      ['显式亮色', explicitLightTheme],
    ]) {
      for (const tone of ['neutral', 'info', 'success', 'warning', 'danger']) {
        const ratio = contrast(
          theme[`--_dp-title-prefix-${tone}-default-color`],
          theme[`--_dp-title-prefix-${tone}-default-bg`],
        )
        assert.ok(ratio >= 4.5, `${label} ${tone} 徽标对比度 ${ratio.toFixed(2)} 低于 4.5`)
      }
    }
  })
} finally {
  await server.close()
}

function assertsThemeContrast(theme, label) {
  const tipBg = theme['--_dp-hover-tip-default-bg']
  const matchBg = theme['--_dp-hover-tip-match-default-bg']
  const tooltipRatio = contrast(theme['--_dp-hover-tip-default-color'], tipBg)
  assert.ok(tooltipRatio >= 4.5, `${label} 提示框正文对比度 ${tooltipRatio.toFixed(2)} 低于 4.5`)
  const foreground = parseColor(theme['--_dp-hover-tip-match-default-color'])
  const background = composite(parseColor(matchBg), parseColor(tipBg))
  const matchRatio = contrast(theme['--_dp-hover-tip-match-default-color'], `#${background.map((c) => Math.round(c).toString(16).padStart(2, '0')).join('')}`)
  assert.ok(matchRatio >= 4.5, `${label} 命中文字对比度 ${matchRatio.toFixed(2)} 低于 4.5`)
  assert.equal(foreground[3], 1)
}
