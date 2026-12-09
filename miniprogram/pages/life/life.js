const api = require('../../utils/api')
const f = require('../../utils/format')
const theme = require('../../utils/theme')
const C = theme.color

function view(o) {
  const n = o.network.data
  const p = n && n.products[0]
  const live = o.power.data
  const kwh = live ? live.kwh : (o.power.last ? o.power.last.kwh : null)
  const e = o.ecard.data
  return {
    linked: o.linked, expired: o.status === 'expired', demo: !!o.demo,
    net: n ? {
      balance: f.money(n.balance), status: n.status || '未知', arrears: n.arrears || '未知', updated: f.stamp(n.updated),
      product: p ? p.name : '', used: p ? p.used : '', freeGb: p && p.free_gb, freeLeft: p && p.free_left_gb,
      freePct: p && p.free_left_pct !== null ? Math.round(p.free_left_pct) : 0, over: p ? p.over_gb : 0,
      freeColor: !p || p.free_left_pct === null ? C.primary : p.free_left_pct > 35 ? C.green : p.free_left_pct > 15 ? C.amber : C.red,
      overText: p && p.over_gb > 0 ? '，已超出 ' + p.over_gb + ' GB' : '',
      packages: p ? p.packages.map(k => ({ ...k, pct: k.remain_pct === null ? 0 : Math.round(k.remain_pct) })) : [],
      mode: p ? p.mode : ''
    } : null,
    netError: o.network.error,
    power: {
      kwh, level: kwh === null ? '' : kwh < 20 ? 'critical' : kwh < 50 ? 'warning' : 'healthy',
      room: live ? (live.room_name || live.room) : o.power.dorm.room, when: live ? f.stamp(live.updated) + ' 查询' : (o.power.last ? f.stamp(o.power.last.at) + ' 手动记录' : ''),
      daily: o.power.estimate ? o.power.estimate.daily : '–', left: o.power.estimate && o.power.estimate.days_left !== null ? o.power.estimate.days_left : '–',
      threshold: o.power.dorm.threshold, auto: o.power.auto, hasRoom: !!o.power.dorm.room, low: o.power.low, error: o.power.error,
      scale: kwh === null ? 0 : Math.min(100, kwh <= 20 ? kwh / 20 * 25 : kwh <= 50 ? 25 + (kwh - 20) / 30 * 25 : kwh <= 100 ? 50 + (kwh - 50) / 50 * 25 : kwh <= 200 ? 75 + (kwh - 100) / 100 * 25 : 100)
    },
    card: e ? {
      balance: f.money(e.balance), expense: f.money(e.month.expense), income: f.money(e.month.income), count: e.month.count,
      recent: e.month.recent.slice(0, 12).map(t => ({ ...t, cls: t.amount < 0 ? 'out' : 'in', when: t.time.slice(5, 16), amountText: (t.amount > 0 ? '+' : '') + t.amount.toFixed(2) })),
      updated: f.stamp(e.updated)
    } : null,
    cardError: o.ecard.error,
    tiles: tiles(n, p, kwh, o, e)
  }
}

/** 顶部四个大数字，与网页版 Life.tsx 的 LifeStats 一致：只用下面几张卡片已经有的数据 */
function tiles(n, p, kwh, o, e) {
  const out = []
  if (n) out.push({ tone: 'tone-inverse', k: '校园网余额', n: f.money(n.balance), u: '元', s: '状态 ' + (n.status || '未知') + (n.arrears ? (n.arrears === '否' ? ' · 未欠费' : ' · 欠费') : '') })
  if (kwh !== null && kwh !== undefined) {
    const critical = (o.power.data ? o.power.data.level === 'critical' : kwh < 20) || o.power.low
    const left = o.power.estimate && o.power.estimate.days_left !== null ? '约还能用 ' + o.power.estimate.days_left + ' 天' : '多查几天就能估算还能用几天'
    out.push({ tone: critical ? 'tone-danger' : 'tone-accent', k: '宿舍剩余电量', n: kwh, u: '度', s: left })
  }
  if (e) out.push({ tone: 'tone-info', k: '校园卡余额', n: f.money(e.balance), u: '元', s: '本月消费 ' + f.money(e.month.expense) + ' 元' })
  if (p && p.mode !== 'unlimited' && p.free_gb !== null) out.push({ tone: '', k: '免费额度剩余', n: p.free_left_gb === null ? '–' : p.free_left_gb, u: 'GB', s: '共 ' + p.free_gb + ' GB' + (p.checkout_date ? ' · ' + p.checkout_date + ' 结算' : '') })
  return out
}

Page({
  data: { v: null, busy: false, kwh: '', c: C },
  async onShow() {
    if (!(await api.requireUser().catch(() => null))) return
    try {
      const o = await api.call('/utilities')
      this.setData({ v: view(o) })
      // 只刷新过期的数据（网费、电费 30 分钟，校园卡 15 分钟）
      if (o.linked && o.status === 'ok' && (o.network.stale || o.ecard.stale || (o.power.auto && o.power.dorm.room && o.power.stale))) this.refresh(false)
    } catch (e) { wx.showToast({ title: e.message, icon: 'none' }) }
  },
  async onPullDownRefresh() { await this.refresh(true); wx.stopPullDownRefresh() },
  async refresh(force) {
    if (!this.data.v || !this.data.v.linked) return
    this.setData({ busy: true })
    try { this.setData({ v: view(await api.call('/utilities/refresh', 'POST', { force })) }) }
    catch (e) { wx.showToast({ title: e.message, icon: 'none' }) }
    finally { this.setData({ busy: false }) }
  },
  onKwh(e) { this.setData({ kwh: e.detail.value }) },
  async record() {
    if (!this.data.kwh) return
    try {
      this.setData({ v: view(await api.call('/utilities/power', 'POST', { kwh: Number(this.data.kwh) })), kwh: '' })
      wx.showToast({ title: '已记录', icon: 'success' })
    } catch (e) { wx.showToast({ title: e.message, icon: 'none' }) }
  },
  async demo() {
    this.setData({ v: view(await api.call('/utilities/demo?variant=packages')) })
  },
  goMe() { wx.navigateTo({ url: '/pages/me/me' }) }
})
