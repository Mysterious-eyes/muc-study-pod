/**
 * 小程序 JS 里用到的颜色都从这里取（tokens.js 由 design/tokens.json 生成，和网页版同一份）。
 * WXML 组件属性（如 progress 的 activeColor）和 wx.showModal 的 confirmColor 不能用 CSS 变量，所以要在 JS 里给。
 */
const T = require('./tokens')

/** 第 i 门课的颜色，算法与网页版 styles.css 的 .sp-cc 一致：色相 = 起始色相 + i × 137.508°（黄金角） */
function courseColor(i) {
  const c = T.course
  const h = ((c.hueStart + i * 137.508) % 360).toFixed(1)
  const hsl = l => `hsl(${h}, ${c.saturation}%, ${l}%)`
  return { bg: hsl(c.bgLightness), fg: hsl(c.fgLightness), bar: hsl(c.barLightness) }
}

/** 课程标签的行内样式 */
function courseStyle(i) {
  const c = courseColor(i)
  return `background:${c.bg};color:${c.fg};box-shadow:inset 6rpx 0 0 ${c.bar}`
}

/** 课程排序与网页版一致：先按同步到的课表顺序，课表里没有的课再按名字排在后面，同一门课颜色固定 */
function courseOrder(timetableNames, titles) {
  const names = timetableNames || []
  const extra = [...new Set(titles)].filter(t => !names.includes(t)).sort()
  return names.concat(extra)
}

module.exports = { color: T.color, course: T.course, courseColor, courseStyle, courseOrder }
