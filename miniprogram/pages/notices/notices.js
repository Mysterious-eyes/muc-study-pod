const api = require('../../utils/api')
const f = require('../../utils/format')

const SCOPES = [{ id: 'for_me', label: '为你筛选' }, { id: 'all', label: '全部' }, { id: 'filtered', label: '已过滤' }]

function decorate(n) {
  const due = n.deadline && f.daysUntil(n.deadline) >= 0 ? n.deadline : ''
  return {
    id: n.id, title: n.title, summary: n.summary, score: n.score, tags: n.tags, read: n.read, forMe: n.for_me,
    src: n.dept || n.source_name, published: n.published || '日期待补充', staff: n.audience === 'staff',
    due: due ? '截止 ' + f.shortDay(due) : '', urgent: due && f.daysUntil(due) <= 3,
    event: !due && n.event_at && f.daysUntil(n.event_at) >= 0 ? '活动 ' + f.shortDay(n.event_at) : '',
    llm: (n.reasons || []).some(r => r.kind === 'llm')
  }
}

Page({
  data: { scopes: SCOPES, scope: 'for_me', q: '', items: [], total: 0, counts: {}, loading: false },
  async onShow() {
    if (!(await api.requireUser().catch(() => null))) return
    if (!this.data.items.length) this.load()
  },
  async onPullDownRefresh() { await this.load(); wx.stopPullDownRefresh() },
  onReachBottom() { if (this.data.items.length < this.data.total) this.load(true) },
  setScope(e) { this.setData({ scope: e.currentTarget.dataset.id }); this.load() },
  onSearch(e) { this.setData({ q: e.detail.value }); this.load() },
  async load(more = false) {
    if (this.data.loading) return
    this.setData({ loading: true })
    const offset = more ? this.data.items.length : 0
    const q = this.data.q.trim()
    try {
      const r = await api.call(`/notices?scope=${this.data.scope}&limit=20&offset=${offset}` + (q ? '&q=' + encodeURIComponent(q) : ''))
      const list = r.items.map(decorate)
      const items = more ? this.data.items.concat(list) : list
      this.setData({ items, total: r.total, counts: r.counts, noMore: items.length > 0 && items.length === r.total })
    } catch (e) {
      wx.showToast({ title: e.message, icon: 'none' })
    } finally {
      this.setData({ loading: false })
    }
  },
  open(e) { wx.navigateTo({ url: '/pages/notice/notice?id=' + e.currentTarget.dataset.id }) }
})
