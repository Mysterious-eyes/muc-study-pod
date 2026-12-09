const api = require('../../utils/api')
const f = require('../../utils/format')

// 管理后台（只有管理员能进）：平台大模型接口、论文模块数据存储。与网页版“管理后台”同一套接口。
// 导出和下载备份要存文件，请在网页版操作；小程序里可以看占用、清空某位同学的数据、在服务器上做备份。
const SOURCE = { admin: '管理后台（这里保存的配置）', env: '服务器 .env 配置文件', none: '还没有配置' }

function size(b) {
  if (b >= 1073741824) return (b / 1073741824).toFixed(1) + ' GB'
  if (b >= 1048576) return (b / 1048576).toFixed(1) + ' MB'
  return b >= 1024 ? Math.round(b / 1024) + ' KB' : (b || 0) + ' B'
}

Page({
  data: {
    denied: false, llm: null, form: { base_url: '', model: '', api_key: '' }, keyHint: '',
    msg: '', msgOk: true, busy: '', rows: [], backups: [], stats: null, freeText: ''
  },
  async onShow() {
    const user = await api.requireUser().catch(() => null)
    if (!user) return
    if (!user.admin) return this.setData({ denied: true })
    this.loadLlm()
    this.loadStorage()
  },
  async onPullDownRefresh() {
    await Promise.all([this.loadLlm(), this.loadStorage()])
    wx.stopPullDownRefresh()
  },
  say(text, ok = true) { this.setData({ msg: text, msgOk: ok }) },
  async run(name, fn) {
    this.setData({ busy: name, msg: '' })
    try { await fn() } catch (e) { this.say(e.message, false) } finally { this.setData({ busy: '' }) }
  },

  // ---------- 平台大模型 ----------
  async loadLlm() {
    try { this.showLlm(await api.call('/admin/llm')) } catch (e) { this.say(e.message, false) }
  },
  showLlm(v) {
    this.setData({
      llm: { ...v, sourceText: SOURCE[v.source], updatedText: v.updated ? f.stamp(v.updated) : '', canReset: v.source === 'admin' },
      form: { base_url: v.base_url, model: v.model, api_key: '' },
      keyHint: v.has_key ? `已保存（${v.key_hint}），留空保持不变` : '填写服务商开放平台的密钥'
    })
  },
  onField(e) {
    const field = e.currentTarget.dataset.field
    const patch = { ['form.' + field]: e.detail.value }
    if (field === 'base_url' && this.data.llm) {
      const same = e.detail.value.trim().replace(/\/+$/, '') === this.data.llm.base_url
      patch.keyHint = this.data.llm.has_key && same ? `已保存（${this.data.llm.key_hint}），留空保持不变` : '换了接口地址，请重新填写密钥'
    }
    this.setData(patch)
  },
  saveLlm() {
    this.run('save', async () => {
      const v = await api.call('/admin/llm', 'PUT', this.data.form)
      this.showLlm(v)
      await api.refreshSession()
      this.say('已保存，全平台立即改用 ' + v.model)
    })
  },
  testLlm() {
    this.run('test', async () => {
      const r = await api.call('/admin/llm/test', 'POST', this.data.form)
      this.say(`连接成功：${r.model} 回复“${r.reply}”`)
    })
  },
  resetLlm() {
    const llm = this.data.llm
    wx.showModal({
      title: '恢复 .env 配置',
      content: llm.env.configured ? `删除这里保存的配置，改回服务器 .env 里的配置（${llm.env.model}）？` : '删除这里保存的配置？服务器 .env 里没有配置，平台会暂时不接大模型。',
      success: res => {
        if (!res.confirm) return
        this.run('reset', async () => {
          const v = await api.call('/admin/llm', 'DELETE')
          this.showLlm(v)
          this.say(v.available ? `已改回 .env 里的配置（${v.model}）` : '已删除，平台现在不接大模型')
        })
      }
    })
  },

  // ---------- 论文模块数据存储 ----------
  async loadStorage() {
    try {
      const d = await api.call('/papers/admin/storage')
      const used = d.users.filter(u => u.has_data)
      const sum = k => used.reduce((n, u) => n + (u[k] || 0), 0)
      this.setData({
        rows: d.users.map(u => ({ ...u, sizeText: size(u.bytes), when: u.updated ? f.stamp(u.updated) : '', showName: !!u.name && u.name !== u.display })),
        backups: d.backups.map(b => ({ ...b, sizeText: size(b.bytes), when: f.stamp(b.created) })),
        stats: { users: used.length, total: size(d.total_bytes), saved: sum('saved'), notes: sum('notes'), pdfs: sum('pdfs') },
        freeText: size(d.disk_free)
      })
    } catch (e) { this.say(e.message, false) }
  },
  dropSpace(e) {
    const row = this.data.rows[e.currentTarget.dataset.i]
    wx.showModal({
      title: '清空论文数据',
      content: `清空「${row.display}」的论文库、笔记、研究方向、专题导图和 PDF？无法恢复，建议先备份。`,
      confirmText: '清空',
      success: res => {
        if (!res.confirm) return
        this.run('drop', async () => {
          await api.call('/papers/admin/storage/' + row.space, 'DELETE')
          await this.loadStorage()
          this.say(`已清空「${row.display}」的论文数据`)
        })
      }
    })
  },
  backupAll() {
    this.run('backup', async () => {
      const r = await api.call('/papers/admin/backups', 'POST')
      await this.loadStorage()
      this.say(`已备份 ${r.spaces} 位同学的数据（${size(r.bytes)}）：${r.name}。下载请用网页版的管理后台。`)
    })
  },
  removeBackup(e) {
    const b = this.data.backups[e.currentTarget.dataset.i]
    wx.showModal({
      title: '删除备份', content: `删除 ${b.name}？删除后无法恢复。`, confirmText: '删除',
      success: res => {
        if (res.confirm) this.run('rm', async () => { await api.call('/papers/admin/backups/' + b.name, 'DELETE'); await this.loadStorage() })
      }
    })
  }
})
