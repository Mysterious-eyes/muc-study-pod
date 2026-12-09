const api = require('../../utils/api')
const f = require('../../utils/format')

const LEVELS = ['本科', '硕士', '博士']
const CAMPUSES = ['海淀', '丰台', '海南']

Page({
  data: { user: null, account: null, levels: LEVELS, campuses: CAMPUSES, profile: {}, levelIndex: -1, campusIndex: -1, notes: [], unread: 0 },
  async onShow() {
    const user = await api.requireUser().catch(() => null)
    if (!user) return
    const s = await api.refreshSession()
    const p = s.user.profile || {}
    this.setData({ user: s.user, profile: p, levelIndex: LEVELS.indexOf(p.level), campusIndex: CAMPUSES.indexOf(p.campus) })
    api.call('/auth/campus/status').then(r => this.setData({ account: r.account && { ...r.account, checked: f.stamp(r.account.checked) } })).catch(() => {})
    api.call('/alerts/notifications').then(r => this.setData({ notes: r.items.slice(0, 10).map(n => ({ ...n, when: f.stamp(n.created) })), unread: r.unread })).catch(() => {})
  },
  onLevel(e) { const i = Number(e.detail.value); this.setData({ levelIndex: i, 'profile.level': LEVELS[i] }) },
  onCampus(e) { const i = Number(e.detail.value); this.setData({ campusIndex: i, 'profile.campus': CAMPUSES[i] }) },
  onField(e) { this.setData({ ['profile.' + e.currentTarget.dataset.field]: e.detail.value }) },
  async save() {
    try {
      await api.call('/auth/profile', 'PUT', this.data.profile)
      await api.refreshSession()
      wx.showToast({ title: '已保存', icon: 'success' })
    } catch (e) { wx.showToast({ title: e.message, icon: 'none' }) }
  },
  async readAll() {
    await api.call('/alerts/notifications/read', 'POST', {})
    this.setData({ unread: 0, notes: this.data.notes.map(n => ({ ...n, read: 1 })) })
  },
  relogin() { wx.navigateTo({ url: '/pages/login/login' }) },
  openAdmin() { wx.navigateTo({ url: '/pages/admin/admin' }) },
  async logout() {
    await api.logout()
    wx.reLaunch({ url: '/pages/login/login' })
  }
})
