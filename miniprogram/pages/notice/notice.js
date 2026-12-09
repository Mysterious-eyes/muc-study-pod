const api = require('../../utils/api')
const f = require('../../utils/format')

Page({
  data: { id: '', n: null, reasons: [], paragraphs: [], scheduled: false, canSchedule: false, llm: false, summary: '', busy: false },
  async onLoad(q) {
    this.setData({ id: q.id })
    const [n, ids, platform] = await Promise.all([
      api.call('/notices/' + q.id), api.call('/schedule/notices').catch(() => ({ ids: [] })), api.call('/platform').catch(() => ({ llm: {} }))])
    const text = n.content || n.summary || ''
    // 不用正则后行断言：旧版 iOS 微信不支持
    const paragraphs = text.replace(/([。！？；])\s*/g, '$1\u0001').split(/\u0001|\s{2,}/).reduce((acc, s) => {
      if (!s.trim()) return acc
      const last = acc[acc.length - 1]
      if (last && last.length < 90) acc[acc.length - 1] = last + s; else acc.push(s)
      return acc
    }, [])
    this.setData({
      n: { ...n, dueText: n.deadline ? '截止 ' + f.dayLabel(n.deadline) : '', eventText: n.event_at ? '活动 ' + f.dayLabel(n.event_at) : '' },
      reasons: (n.reasons || []).map(r => ({ ...r, cls: r.delta < 0 ? 'minus' : 'plus', sign: r.delta > 0 ? '+' + r.delta : String(r.delta) })),
      paragraphs, summary: n.ai_summary || '', llm: !!(platform.llm && platform.llm.available),
      scheduled: ids.ids.includes(q.id), canSchedule: !!(n.deadline || n.event_at)
    })
  },
  async toggleSchedule() {
    try {
      if (this.data.scheduled) {
        await api.call('/schedule/from-notice/' + this.data.id, 'DELETE')
        this.setData({ scheduled: false }); wx.showToast({ title: '已从日程移除', icon: 'none' })
      } else {
        await api.call('/schedule/from-notice', 'POST', { notice_id: this.data.id })
        this.setData({ scheduled: true }); wx.showToast({ title: '已加入日程', icon: 'success' })
      }
    } catch (e) { wx.showToast({ title: e.message, icon: 'none' }) }
  },
  async star() {
    const d = await api.call(`/notices/${this.data.id}/state`, 'POST', { starred: !this.data.n.starred })
    this.setData({ 'n.starred': d.starred })
  },
  async feedback(e) {
    const v = e.currentTarget.dataset.v
    const d = await api.call(`/notices/${this.data.id}/state`, 'POST', { feedback: this.data.n.feedback === v ? '' : v })
    this.setData({ 'n.feedback': d.feedback, 'n.for_me': d.for_me })
    wx.showToast({ title: d.feedback === 'useful' ? '会保留在“为你筛选”里' : d.feedback === 'irrelevant' ? '不再出现在“为你筛选”' : '已取消标记', icon: 'none' })
  },
  async aiSummary() {
    this.setData({ busy: true })
    try { this.setData({ summary: (await api.call(`/notices/${this.data.id}/summary`, 'POST')).text }) }
    catch (e) { wx.showToast({ title: e.message, icon: 'none' }) }
    finally { this.setData({ busy: false }) }
  },
  copyLink() {
    // 小程序不能直接打开学校网站，复制链接后在浏览器里打开
    wx.setClipboardData({ data: this.data.n.url, success: () => wx.showToast({ title: '链接已复制，在浏览器打开', icon: 'none' }) })
  }
})
