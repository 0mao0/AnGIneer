// pdf.js 浏览器构建在 Node 模块求值阶段就会构造 DOMMatrix。
// PDF_Viewer 的 SSR 展示契约测试不加载文档，只需让组件模块可导入。
export const GlobalWorkerOptions = {}
export const Util = { transform: () => [] }
export const getDocument = () => {
  throw new Error('pdfjs stub: only available in the SSR presentation test')
}
