const api = require('../../utils/api')

// 与网页版 PaperNest 的三个视图一致：每日论文、经典必读、我的论文库
const VIEWS = [{ id: 'today', label: '每日论文' }, { id: 'classics', label: '经典必读' }, { id: 'library', label: '我的论文库' }]
const MODES = {
  today: [{ id: 'recommended', label: '每日精选' }, { id: 'all', label: '全部候选' }, { id: 'filtered', label: '被过滤的' }, { id: 'extended', label: '延伸阅读' }],
  classics: [{ id: 'personal', label: '我的方向榜' }, { id: 'all', label: '全部精选榜' }],
  library: []
}
const STATUSES = ['', '未读', '稍后读', '正在读', '已读']
const EMPTY = {
  today: '暂时没有符合条件的新论文。服务器每天按研究方向抓取，没有足够相关的论文时不凑数。',
  classics: '这里还没有论文。',
  library: '论文库是空的：在“每日论文”或“经典必读”里点“收藏”。'
}

function plain(text) {
  return String(text || '').replace(/\[([^\]]+)\]\([^)]*\)/g, '$1').replace(/[#*>`_]/g, '').replace(/\s+/g, ' ').trim()
}

function card(p, view) {
  const authors = p.authors || []
  const excluded = (p.excluded || []).length > 0
  const curated = view === 'classics' && p.curation
  const ai = !curated && ((p.analysis && p.analysis.summary) || (p.summary && p.summary.text))
  return {
    id: p.id, title: p.title, authors: authors.slice(0, 3).join(' · ') + (authors.length > 3 ? ' 等' : ''),
    pill: p.classic ? '经典精选' : (p.source || '论文'), date: (p.published || '').slice(0, 10), pdf: !!p.pdf_file,
    status: p.status && p.status !== '未读' ? p.status : '', saved: !!p.saved,
    text: plain(curated || ai || p.curation || p.abstract || '暂无摘要，可在网页版更新元数据或上传 PDF。').slice(0, 150),
    ai: !!ai, excluded, reasonLabel: excluded ? '筛除依据' : '推荐依据',
    reason: excluded ? p.excluded.join('；') : (p.reasons || []).join('；'),
    rank: view === 'classics' && p.classic_rank ? `#${p.classic_rank} · ${p.classic_grade || ''} 级` : '',
    tags: (p.tags || []).slice(0, 3)
  }
}

Page({
  data: {
    views: VIEWS, view: 'today', modes: MODES.today, mode: 'recommended', statuses: STATUSES, status: '', q: '',
    directions: [], dirNames: [], dirIndex: 0, multiDir: false, items: [], loading: false, daily: '', error: '', emptyText: '', ready: false,
    modelText: ''
  },
  async onShow() {
    if (!(await api.requireUser().catch(() => null))) return
    this.refreshModel()
    if (this.data.ready) return this.load()
    try {
      const boot = await api.call('/papernest/bootstrap')
      const directions = boot.directions || []
      this.setData({ ready: true, directions, dirNames: directions.map(d => d.name), multiDir: directions.length > 1 })
      if (directions.length) this.ensureDaily()
      await this.load()
    } catch (e) { this.setData({ error: e.message }) }
  },
  async onPullDownRefresh() { await this.load(); wx.stopPullDownRefresh() },
  async refreshModel() {
    // 论文模块正在用哪个大模型：平台的，还是自己单独配置的
    try {
      const s = await api.call('/papernest/settings')
      const u = s.in_use
      this.setData({ modelText: !u ? '未配置' : u.own ? `自己配置的 ${u.name}` : s.host_llm && s.host_llm.available ? `平台模型 ${u.model}` : '平台未配置' })
    } catch (e) { /* 读不到时不显示 */ }
  },
  openModel() { wx.navigateTo({ url: '/pages/papermodel/papermodel' }) },
  direction() {
    const d = this.data.directions[this.data.dirIndex]
    return d ? d.id : ''
  },
  async ensureDaily() {
    // 和网页版一样：进入“每日论文”时请服务器准备今天的清单，已经准备好就直接返回
    try {
      const s = await api.call('/papernest/daily/ensure', 'POST', { direction_id: this.direction() })
      this.showDaily(s)
      if (this.data.view === 'today') this.load()
    } catch (e) { /* 清单准备失败时仍显示上一份结果 */ }
  },
  showDaily(s) {
    if (!s || !s.created) return this.setData({ daily: s && s.job ? '正在获取今天的论文…' : '' })
    this.setData({ daily: `${s.day} 清单 · ${s.stale ? '上一份结果' : s.state === 'partial' ? '部分来源未完整' : '已完成'}` })
  },
  setView(e) {
    const view = e.currentTarget.dataset.id
    const modes = MODES[view]
    this.setData({ view, modes, mode: modes.length ? modes[0].id : '', items: [] })
    this.load()
  },
  setMode(e) { this.setData({ mode: e.currentTarget.dataset.id }); this.load() },
  setStatus(e) { this.setData({ status: e.currentTarget.dataset.s }); this.load() },
  onSearch(e) { this.setData({ q: e.detail.value }); this.load() },
  pickDirection(e) { this.setData({ dirIndex: Number(e.detail.value) }); this.ensureDaily(); this.load() },
  async load() {
    const seq = (this.seq = (this.seq || 0) + 1)
    const { view, mode, status, q } = this.data
    if (view === 'today' && !this.direction()) return this.setData({ items: [], loading: false, emptyText: '' })
    this.setData({ loading: true, error: '' })
    try {
      const query = [['view', view], ['direction_id', this.direction()], ['mode', mode],
        ['status', view === 'library' ? status : ''], ['q', view === 'library' ? q.trim() : '']]
        .map(([k, v]) => k + '=' + encodeURIComponent(v)).join('&')
      const rows = await api.call('/papernest/papers?' + query)
      if (seq !== this.seq) return
      this.setData({ items: rows.map(p => card(p, view)), emptyText: EMPTY[view] })
      if (view === 'today') api.call('/papernest/daily/status?direction_id=' + encodeURIComponent(this.direction())).then(s => this.showDaily(s)).catch(() => {})
    } catch (e) {
      if (seq === this.seq) this.setData({ error: e.message })
    } finally {
      if (seq === this.seq) this.setData({ loading: false })
    }
  },
  async save(e) {
    const i = e.currentTarget.dataset.i
    const it = this.data.items[i]
    try {
      const p = await api.call('/papernest/papers/' + encodeURIComponent(it.id), 'PATCH', { saved: !it.saved })
      this.setData({ [`items[${i}].saved`]: !!p.saved })
      wx.showToast({ title: p.saved ? '已收藏到论文库' : '已取消收藏', icon: 'none' })
    } catch (err) { wx.showToast({ title: err.message, icon: 'none' }) }
  },
  async later(e) {
    const i = e.currentTarget.dataset.i
    try {
      await api.call('/papernest/papers/' + encodeURIComponent(this.data.items[i].id), 'PATCH', { saved: true, status: '稍后读' })
      this.setData({ [`items[${i}].saved`]: true, [`items[${i}].status`]: '稍后读' })
      wx.showToast({ title: '已加入稍后读', icon: 'none' })
    } catch (err) { wx.showToast({ title: err.message, icon: 'none' }) }
  },
  open(e) { wx.navigateTo({ url: '/pages/paper/paper?id=' + encodeURIComponent(e.currentTarget.dataset.id) }) }
})
