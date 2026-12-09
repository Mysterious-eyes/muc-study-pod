const api = require('../../utils/api')
const { API_BASE } = require('../../config')

Page({
  data: {
    mode: 'campus', sid: '', password: '', name: '', localPassword: '',
    captcha: '', captchaImage: '', pending: '', busy: false, error: '',
    showServer: false, server: ''
  },
  onLoad() {
    this.setData({ server: wx.getStorageSync('apiBase') || API_BASE })
  },
  switchMode(e) { this.setData({ mode: e.currentTarget.dataset.mode, error: '' }) },
  onInput(e) { this.setData({ [e.currentTarget.dataset.field]: e.detail.value }) },
  toggleServer() { this.setData({ showServer: !this.data.showServer }) },
  saveServer() {
    const v = this.data.server.trim().replace(/\/+$/, '')
    if (!/^https?:\/\//.test(v)) return this.setData({ error: '服务器地址要以 http:// 或 https:// 开头' })
    wx.setStorageSync('apiBase', v)
    wx.showToast({ title: '已保存', icon: 'success' })
  },
  resetServer() {
    // 清掉这台手机上临时填过的地址，回到 config.js 里的服务器
    wx.removeStorageSync('apiBase')
    this.setData({ server: API_BASE, error: '' })
    wx.showToast({ title: '已恢复默认', icon: 'success' })
  },
  async submitCampus() {
    const { sid, password, captcha, pending } = this.data
    if (!sid.trim() || !password) return this.setData({ error: '请填写学号和统一认证密码' })
    this.setData({ busy: true, error: '' })
    try {
      await api.refreshSession()
      const r = await api.call('/auth/campus', 'POST', { student_id: sid.trim(), password, captcha, pending })
      if (!r.ok && r.captcha) {
        // 学校要求验证码：图片原样给本人看，由本人输入后再提交一次
        this.setData({ captchaImage: r.captcha, pending: r.pending, captcha: '', error: r.message || '学校要求输入验证码' })
        return
      }
      this.setData({ password: '', captcha: '', captchaImage: '', pending: '' })
      await this.done(r.session)
    } catch (e) {
      this.setData({ error: e.message, captchaImage: '', pending: '' })
    } finally {
      this.setData({ busy: false })
    }
  },
  async submitLocal() {
    const { name, localPassword } = this.data
    if (!name.trim() || !localPassword) return this.setData({ error: '请填写用户名和密码' })
    this.setData({ busy: true, error: '' })
    try {
      await api.refreshSession()
      const r = await api.call('/auth/login', 'POST', { name: name.trim(), password: localPassword })
      this.setData({ localPassword: '' })
      await this.done(r.session)
    } catch (e) {
      this.setData({ error: e.message })
    } finally {
      this.setData({ busy: false })
    }
  },
  async done(session) {
    if (!session) throw new Error('服务器没有返回会话，请确认后端已更新到支持小程序的版本')
    await api.saveSession(session)
    wx.switchTab({ url: '/pages/index/index' })
  }
})
