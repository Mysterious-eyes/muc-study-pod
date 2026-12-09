/** 把智能体回复里常见的 Markdown（加粗、列表、引用、链接）转成 rich-text 能显示的 HTML。
 * rich-text 只认行内样式，颜色从 utils/theme.js 取（与网页版同一套设计变量）。 */
const C = require('./theme').color
function esc(s) {
  return s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
}

function inline(s) {
  return esc(s)
    .replace(/\*\*(.+?)\*\*/g, '<b>$1</b>')
    .replace(/\[([^\]]+)\]\((https?:[^)]+)\)/g, `<span style="color:${C.primary};text-decoration:underline">$1</span>`)
    .replace(/`([^`]+)`/g, `<span style="background:${C.surface2};padding:0 4px;border-radius:4px">$1</span>`)
}

function toHtml(md) {
  const out = []
  for (const raw of String(md || '').split('\n')) {
    const line = raw.trimEnd()
    if (!line.trim()) { out.push('<div style="height:8px"></div>'); continue }
    let m
    if ((m = line.match(/^\s*[-*]\s+(.*)$/))) out.push(`<div style="padding-left:14px">• ${inline(m[1])}</div>`)
    else if ((m = line.match(/^\s*(\d+)\.\s+(.*)$/))) out.push(`<div style="padding-left:14px">${m[1]}. ${inline(m[2])}</div>`)
    else if ((m = line.match(/^>\s?(.*)$/))) out.push(`<div style="border-left:3px solid ${C.line2};padding-left:10px;color:${C.muted}">${inline(m[1])}</div>`)
    else if ((m = line.match(/^#{1,4}\s+(.*)$/))) out.push(`<div style="font-weight:600">${inline(m[1])}</div>`)
    else out.push(`<div>${inline(line)}</div>`)
  }
  return out.join('')
}

module.exports = { toHtml }
