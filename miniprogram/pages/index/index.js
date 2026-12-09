const api = require('../../utils/api')
const f = require('../../utils/format')

const KIND = { class: '课程', todo: '待办', homework: '作业', exam: '考试', paper: '读论文', notice: '截止', event: '活动' }

Page({
  data: { user: null, hello: '', today: '', weather: null, brief: null, classes: [], upcoming: [], fees: null, reading: [], toRead: [], ask: '', loading: true },
  async onShow() {
    const user = await api.requireUser().catch(() => null)
    if (!user) return
    const h = new Date().getHours()
    this.setData({ user, hello: h < 11 ? '早上好' : h < 14 ? '中午好' : h < 18 ? '下午好' : '晚上好', today: f.dayLabel(f.iso(new Date())).split(' · ')[0] })
    this.load()
  },
  async onPullDownRefresh() {
    await this.load()
    wx.stopPullDownRefresh()
  },
  async load() {
    try {
      const [brief, weather] = await Promise.all([api.call('/agent/brief'), api.call('/weather').catch(() => null)])
      const parts = brief.parts || {}
      const sc = parts.schedule || { upcoming: [], overdue: [] }
      const todayIso = f.iso(new Date())
      const u = parts.utilities
      const pp = parts.papers || { reading: [], to_read: [] }
      this.setData({
        loading: false,
        weather: weather && weather.ok ? weather : null,
        reading: (pp.reading || []).slice(0, 1), toRead: (pp.to_read || []).slice(0, 2),
        brief: { forMe: parts.notices ? parts.notices.counts.for_me : '–', filtered: parts.notices ? parts.notices.counts.filtered : '–',
                 news: (parts.notices ? parts.notices.new_notices : []).slice(0, 3) },
        classes: sc.upcoming.filter(i => i.kind === 'class' && i.due === todayIso),
        upcoming: sc.upcoming.filter(i => i.kind !== 'class').slice(0, 5).map(i => ({ ...i, label: KIND[i.kind] || '待办', when: f.dayLabel(i.due) + (i.time ? ' ' + i.time : '') })),
        fees: u ? {
          net: u.network.balance !== null && u.network.balance !== undefined ? f.money(u.network.balance) + ' 元' : (u.network.linked ? '待查询' : '未绑定'),
          netNote: u.network.free_left_gb !== null && u.network.free_left_gb !== undefined ? `免费额度剩 ${u.network.free_left_gb} GB` : '校园网',
          power: u.power.kwh !== null && u.power.kwh !== undefined ? u.power.kwh + ' 度' : (u.power.last ? u.power.last.kwh + ' 度' : '–'),
          powerLow: !!u.power.low,
          card: u.ecard.balance !== null && u.ecard.balance !== undefined ? f.money(u.ecard.balance) + ' 元' : '–'
        } : null
      })
    } catch (e) {
      this.setData({ loading: false })
      wx.showToast({ title: e.message, icon: 'none' })
    }
  },
  onAsk(e) { this.setData({ ask: e.detail.value }) },
  send() {
    const q = this.data.ask.trim()
    if (!q) return
    getApp().globalData.pendingQuestion = q
    this.setData({ ask: '' })
    wx.switchTab({ url: '/pages/agent/agent' })
  },
  openNotice(e) { wx.navigateTo({ url: '/pages/notice/notice?id=' + e.currentTarget.dataset.id }) },
  goNotices() { wx.switchTab({ url: '/pages/notices/notices' }) },
  goSchedule() { wx.navigateTo({ url: '/pages/schedule/schedule' }) },
  goPapers() { wx.switchTab({ url: '/pages/papers/papers' }) },
  openPaper(e) { wx.navigateTo({ url: '/pages/paper/paper?id=' + encodeURIComponent(e.currentTarget.dataset.id) }) },
  goLife() { wx.switchTab({ url: '/pages/life/life' }) },
  goMe() { wx.navigateTo({ url: '/pages/me/me' }) }
})
