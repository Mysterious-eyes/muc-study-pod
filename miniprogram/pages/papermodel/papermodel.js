const api = require('../../utils/api')

// 论文模块单独配置大模型（与网页版论文研读“模型与设置”同一套接口）：
// 不配就用平台统一的模型；在这里保存了自己的服务商和密钥，论文模块就单独用它；清除密钥后回到平台模型。
Page({
  data: { inUse: null, host: null, providers: [], names: [], index: 0, p: null, apiKey: '', model: '', baseUrl: '', busy: '', msg: '', msgOk: true },
  async onShow() {
    if (!(await api.requireUser().catch(() => null))) return
    this.load()
  },
  async load(keep) {
    try {
      const d = await api.call('/papernest/settings')
      const providers = d.providers.filter(x => !x.host)
      const current = keep || (d.in_use && d.in_use.own ? d.in_use.id : providers[0].id)
      const index = Math.max(0, providers.findIndex(x => x.id === current))
      this.setData({ inUse: d.in_use, host: d.host_llm, providers, names: providers.map(x => x.name + (x.has_key ? '（已填密钥）' : '')), index })
      this.pick(index)
    } catch (e) { this.say(e.message, false) }
  },
  pick(index) {
    const p = this.data.providers[index]
    this.setData({ index, p, apiKey: '', model: p.model || '', baseUrl: p.base_url || '' })
  },
  onPick(e) { this.pick(Number(e.detail.value)) },
  onField(e) { this.setData({ [e.currentTarget.dataset.field]: e.detail.value }) },
  say(text, ok = true) { this.setData({ msg: text, msgOk: ok }) },
  async run(name, fn) {
    this.setData({ busy: name, msg: '' })
    try { await fn() } catch (e) { this.say(e.message, false) } finally { this.setData({ busy: '' }) }
  },
  save() {
    const { p, apiKey, model, baseUrl } = this.data
    this.run('save', async () => {
      const body = { model: model.trim(), base_url: baseUrl.trim() }
      if (apiKey.trim()) body.api_key = apiKey.trim()
      await api.call('/papernest/providers/' + p.id, 'PUT', body)
      await this.load(p.id)
      const own = this.data.inUse && this.data.inUse.own
      this.say(own ? `论文模块已改用 ${this.data.inUse.name}（${this.data.inUse.model}）` : '已保存。还需要填写密钥，论文模块才会改用它')
    })
  },
  test() {
    const { p } = this.data
    this.run('test', async () => {
      const r = await api.call('/papernest/providers/' + p.id + '/test', 'POST')
      this.say('连接成功：' + r.model)
    })
  },
  clearKey() {
    const { p } = this.data
    wx.showModal({
      title: '清除密钥', content: `清除 ${p.name} 的密钥？论文模块会回到平台模型。`,
      success: res => {
        if (res.confirm) this.run('clear', async () => {
          await api.call('/papernest/providers/' + p.id, 'PUT', { clear_key: true })
          await this.load(p.id)
          this.say('密钥已清除，论文模块回到平台模型')
        })
      }
    })
  },
  useHost() {
    this.run('host', async () => {
      await api.call('/papernest/settings', 'PUT', { active_provider: 'host', deep_provider: '', translate_provider: '' })
      await this.load(this.data.p && this.data.p.id)
      this.say('论文模块已改回平台模型')
    })
  }
})
