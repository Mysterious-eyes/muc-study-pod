const WEEK = '日一二三四五六'

function iso(d) {
  const p = n => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`
}

function parse(s) {
  const [y, m, d] = String(s).slice(0, 10).split('-').map(Number)
  return new Date(y, m - 1, d)
}

function daysUntil(s) {
  const t = new Date(); t.setHours(0, 0, 0, 0)
  return Math.round((parse(s) - t) / 86400000)
}

/** “12月20日 周日 · 3 天后” */
function dayLabel(s) {
  if (!s) return ''
  const d = parse(s)
  const diff = daysUntil(s)
  const rel = diff === 0 ? '今天' : diff === 1 ? '明天' : diff === 2 ? '后天' : diff > 0 ? `${diff} 天后` : `${-diff} 天前`
  return `${d.getMonth() + 1}月${d.getDate()}日 周${WEEK[d.getDay()]} · ${rel}`
}

function shortDay(s) {
  return dayLabel(s).split(' · ')[0]
}

function stamp(isoText) {
  if (!isoText) return ''
  const d = new Date(isoText)
  const p = n => String(n).padStart(2, '0')
  return `${d.getMonth() + 1}/${d.getDate()} ${p(d.getHours())}:${p(d.getMinutes())}`
}

function money(n) {
  return n === null || n === undefined ? '–' : Number(n).toFixed(2)
}

module.exports = { iso, parse, daysUntil, dayLabel, shortDay, stamp, money }
