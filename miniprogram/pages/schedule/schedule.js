const api = require('../../utils/api')
const f = require('../../utils/format')
const theme = require('../../utils/theme')

const KIND = { class: '课程', todo: '待办', homework: '作业', exam: '考试', paper: '读论文', notice: '通知截止', event: '活动' }
const ADDABLE = ['todo', 'homework', 'exam', 'paper']

Page({
  data: {
    days: [], overdue: [], timetable: null, campus: false, syncing: false,
    form: { title: '', due: '', time: '', kindIndex: 0 }, kinds: ADDABLE.map(k => KIND[k])
  },
  async onShow() {
    const user = await api.requireUser().catch(() => null)
    if (!user) return
    this.setData({ campus: !!user.campus, 'form.due': this.data.form.due || f.iso(new Date()) })
    this.load()
  },
  async onPullDownRefresh() { await this.load(); wx.stopPullDownRefresh() },
  async load() {
    const start = new Date(); start.setDate(start.getDate() - 14)
    const end = new Date(); end.setDate(end.getDate() + 30)
    try {
      const [r, tt] = await Promise.all([api.call(`/schedule?start=${f.iso(start)}&end=${f.iso(end)}`), api.call('/schedule/timetable').catch(() => ({}))])
      const today = f.iso(new Date())
      const groups = {}
      const overdue = []
      // 每门课一种颜色，排序和网页版一样：先课表顺序，再按名字
      const t0 = tt.timetable
      const order = theme.courseOrder(t0 && t0.courses ? t0.courses.map(c => c.name) : [], r.items.filter(i => i.kind === 'class').map(i => i.title))
      for (const i of r.items) {
        const n = i.kind === 'class' ? order.indexOf(i.title) : -1
        const item = { ...i, label: KIND[i.kind] || '待办', own: i.origin === 'mine' && i.kind !== 'class' && !i.notice_id, kstyle: n >= 0 ? theme.courseStyle(n) : '' }
        if (i.due < today) {
          if (item.own && !i.done) overdue.push({ ...item, when: f.shortDay(i.due) })
          continue
        }
        (groups[i.due] = groups[i.due] || []).push(item)
      }
      const days = Object.keys(groups).sort().map(d => ({ date: d, label: f.dayLabel(d), items: groups[d] }))
      const t = tt.timetable
      this.setData({ days, overdue, timetable: t && t.synced ? { name: t.term ? t.term.name : '', count: t.courses.length } : null })
    } catch (e) { wx.showToast({ title: e.message, icon: 'none' }) }
  },
  onTitle(e) { this.setData({ 'form.title': e.detail.value }) },
  onDate(e) { this.setData({ 'form.due': e.detail.value }) },
  onTime(e) { this.setData({ 'form.time': e.detail.value }) },
  onKind(e) { this.setData({ 'form.kindIndex': Number(e.detail.value) }) },
  async add() {
    const { title, due, time, kindIndex } = this.data.form
    if (!title.trim()) return wx.showToast({ title: '请填写事项名称', icon: 'none' })
    try {
      await api.call('/schedule', 'POST', { title: title.trim(), due, time, kind: ADDABLE[kindIndex] })
      this.setData({ 'form.title': '', 'form.time': '' })
      wx.showToast({ title: '已添加', icon: 'success' })
      this.load()
    } catch (e) { wx.showToast({ title: e.message, icon: 'none' }) }
  },
  itemActions(e) {
    const item = e.currentTarget.dataset.item
    if (!item.own && !item.notice_id) return
    const actions = item.own ? [item.done ? '标记未完成' : '标记完成', '删除'] : ['从日程移除']
    wx.showActionSheet({
      itemList: actions,
      success: async ({ tapIndex }) => {
        try {
          if (!item.own) await api.call('/schedule/from-notice/' + item.notice_id, 'DELETE')
          else if (tapIndex === 0) await api.call('/schedule/' + item.id, 'PATCH', { done: !item.done })
          else await api.call('/schedule/' + item.id, 'DELETE')
          this.load()
        } catch (err) { wx.showToast({ title: err.message, icon: 'none' }) }
      }
    })
  },
  async sync() {
    this.setData({ syncing: true })
    try {
      const r = await api.call('/schedule/timetable/sync', 'POST')
      wx.showToast({ title: `已同步 ${r.courses.length} 门课`, icon: 'none' })
      this.load()
    } catch (e) { wx.showToast({ title: e.message, icon: 'none' }) } finally { this.setData({ syncing: false }) }
  }
})
