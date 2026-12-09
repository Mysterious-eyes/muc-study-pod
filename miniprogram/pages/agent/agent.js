const api = require('../../utils/api')
const md = require('../../utils/md')

const NAMES = {
  search_notices: '检索校园通知', upcoming_deadlines: '查看截止日期', notice_detail: '阅读通知正文', official_links: '查找官网入口',
  search_my_papers: '检索我的论文库', reading_queue: '查看阅读队列', recent_paper_notes: '读取论文笔记', search_knowledge: '检索问答知识库',
  add_schedule_item: '加入日程', my_schedule: '查看日程', weather: '查询天气穿衣', utility_balance: '查询网费电费', daily_brief: '生成今日简报'
}
const KEY = 'agent-history'

Page({
  data: { msgs: [], input: '', busy: false, suggestions: [], mode: '', bottom: '' },
  async onShow() {
    if (!(await api.requireUser().catch(() => null))) return
    if (!this.data.msgs.length) this.setData({ msgs: wx.getStorageSync(KEY) || [] })
    if (!this.data.suggestions.length) api.call('/agent/suggestions').then(r => this.setData({ suggestions: r.items, mode: r.llm && r.llm.available ? r.llm.model : '' })).catch(() => {})
    const q = getApp().globalData.pendingQuestion
    if (q) { getApp().globalData.pendingQuestion = ''; this.ask(q) }
    this.scroll()
  },
  onInput(e) { this.setData({ input: e.detail.value }) },
  send() { const q = this.data.input.trim(); if (q) { this.setData({ input: '' }); this.ask(q) } },
  pick(e) { this.ask(e.currentTarget.dataset.q) },
  async ask(q) {
    if (this.data.busy) return
    const msgs = this.data.msgs.concat([{ role: 'user', content: q }])
    this.setData({ msgs, busy: true })
    this.scroll()
    try {
      const history = msgs.slice(-10).map(m => ({ role: m.role, content: m.content }))
      const r = await api.call('/agent/chat', 'POST', { messages: history })
      const reply = { role: 'assistant', content: r.reply, html: md.toHtml(r.reply), tools: (r.steps || []).map(s => NAMES[s.tool] || s.tool).join('、'), note: r.notice || '' }
      this.save(msgs.concat([reply]))
    } catch (e) {
      this.save(msgs.concat([{ role: 'assistant', content: '出错了：' + e.message, html: md.toHtml('出错了：' + e.message), tools: '' }]))
    } finally {
      this.setData({ busy: false })
      this.scroll()
    }
  },
  save(msgs) {
    const kept = msgs.slice(-40)
    this.setData({ msgs: kept })
    wx.setStorageSync(KEY, kept)
  },
  clear() { this.setData({ msgs: [] }); wx.removeStorageSync(KEY) },
  scroll() { this.setData({ bottom: '' }); setTimeout(() => this.setData({ bottom: 'end' }), 50) }
})
