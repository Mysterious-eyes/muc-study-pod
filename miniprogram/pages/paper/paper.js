const api = require('../../utils/api')
const md = require('../../utils/md')
const theme = require('../../utils/theme')

const STATUSES = ['未读', '稍后读', '正在读', '已读']

function meta(s) {
  return s ? [s.basis, s.model].filter(Boolean).join(' · ') : ''
}

Page({
  data: {
    id: '', p: null, statuses: STATUSES, llm: false, busy: '',
    summaryHtml: '', summaryMeta: '', deepHtml: '', deepMeta: '', zh: null,
    question: '', answers: [], notes: [], noteText: '', notePage: ''
  },
  async onLoad(q) {
    this.setData({ id: decodeURIComponent(q.id || '') })
    api.call('/platform').then(r => this.setData({ llm: !!(r.llm && r.llm.available) })).catch(() => {})
    await this.refresh()
    this.loadNotes()
  },
  path(suffix = '') { return '/papernest/papers/' + encodeURIComponent(this.data.id) + suffix },
  async refresh() {
    try {
      const p = await api.call(this.path())
      const authors = p.authors || []
      this.setData({
        p: {
          title: p.title, authors: authors.slice(0, 8).join(' · ') + (authors.length > 8 ? ' 等' : ''), venue: p.venue || '',
          pill: p.classic ? '经典精选' : (p.source || '论文'), date: (p.published || '').slice(0, 10), status: p.status || '未读',
          saved: !!p.saved, pdf: !!p.pdf_file, canFetch: !p.pdf_file && !!p.pdf_url, url: p.url || p.pdf_url || '',
          abstract: p.abstract || '', curation: p.curation || '', tags: (p.tags || []).slice(0, 6),
          pages: (p.pages || []).length, readPage: p.read_page || 1
        },
        summaryHtml: p.summary && p.summary.text ? md.toHtml(p.summary.text) : '', summaryMeta: meta(p.summary),
        deepHtml: p.deep_summary && p.deep_summary.text ? md.toHtml(p.deep_summary.text) : '', deepMeta: meta(p.deep_summary)
      })
      wx.setNavigationBarTitle({ title: p.title.slice(0, 16) })
    } catch (e) { wx.showToast({ title: e.message, icon: 'none' }) }
  },
  async run(name, fn) {
    if (this.data.busy) return
    this.setData({ busy: name })
    try { await fn() } catch (e) { wx.showToast({ title: e.message, icon: 'none', duration: 2500 }) } finally { this.setData({ busy: '' }) }
  },
  async patch(values) {
    const p = await api.call(this.path(), 'PATCH', values)
    this.setData({ 'p.status': p.status, 'p.saved': !!p.saved })
  },
  setStatus(e) { this.run('status', () => this.patch({ status: e.currentTarget.dataset.s, saved: true })) },
  toggleSave() { this.run('save', () => this.patch({ saved: !this.data.p.saved })) },
  openPdf() {
    this.run('pdf', async () => {
      const filePath = await api.download(this.path('/pdf'))
      await new Promise((resolve, reject) => wx.openDocument({ filePath, fileType: 'pdf', showMenu: true, success: resolve, fail: e => reject(new Error('打不开 PDF（' + e.errMsg + '）')) }))
      if (this.data.p.status === '未读') this.patch({ status: '正在读', saved: true }).catch(() => {})
    })
  },
  fetchPdf() {
    this.run('fetch', async () => {
      await api.call(this.path('/download'), 'POST')
      await this.refresh()
      wx.showToast({ title: '全文已保存', icon: 'success' })
    })
  },
  summary() { this.run('summary', async () => { await api.call(this.path('/summary'), 'POST', {}); await this.refresh() }) },
  deep() { this.run('deep', async () => { await api.call(this.path('/summary'), 'POST', { deep: true }); await this.refresh() }) },
  translateAbstract() {
    if (this.data.zh) return
    this.run('zh', async () => this.setData({ zh: await api.call(this.path('/abstract-zh'), 'POST') }))
  },
  onQuestion(e) { this.setData({ question: e.detail.value }) },
  async askWith(action, text, label) {
    const r = await api.call(this.path('/ask'), 'POST', { action, text, page: this.data.p.readPage })
    this.setData({ answers: this.data.answers.concat([{ q: label, html: md.toHtml(r.text || ''), basis: r.basis || '' }]) })
  },
  ask() {
    const q = this.data.question.trim()
    if (!q) return
    this.run('ask', async () => { await this.askWith('question', q, q); this.setData({ question: '' }) })
  },
  concepts() { this.run('ask', () => this.askWith('concepts', this.data.p.title, '读这篇需要哪些前置知识？')) },
  async loadNotes() {
    try {
      const rows = await api.call('/papernest/notes?paper_id=' + encodeURIComponent(this.data.id))
      this.setData({ notes: rows.map(n => ({ id: n.id, quote: n.quote || '', text: n.text || '', page: n.page || 0, when: (n.created || '').slice(0, 10), area: n.kind === 'area' })) })
    } catch (e) { /* 笔记加载失败不影响阅读 */ }
  },
  onNote(e) { this.setData({ noteText: e.detail.value }) },
  onNotePage(e) { this.setData({ notePage: e.detail.value }) },
  addNote() {
    const text = this.data.noteText.trim()
    if (!text) return
    this.run('note', async () => {
      await api.call('/papernest/notes', 'POST', { paper_id: this.data.id, text, page: Number(this.data.notePage) || 0, kind: 'text' })
      this.setData({ noteText: '', notePage: '' })
      await this.loadNotes()
    })
  },
  removeNote(e) {
    const id = e.currentTarget.dataset.id
    wx.showModal({
      title: '删除这条笔记？', content: '删除后网页版里也看不到了。', confirmColor: theme.color.red,
      success: r => { if (r.confirm) this.run('note', async () => { await api.call('/papernest/notes/' + id, 'DELETE'); await this.loadNotes() }) }
    })
  },
  copyLink() {
    wx.setClipboardData({ data: this.data.p.url, success: () => wx.showToast({ title: '链接已复制，在浏览器打开', icon: 'none' }) })
  }
})
