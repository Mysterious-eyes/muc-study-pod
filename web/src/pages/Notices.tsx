import {useEffect, useMemo, useState} from 'react';
import {CalendarCheck, CalendarPlus, ExternalLink, Filter, LoaderCircle, Paperclip, RefreshCw, Search, Sparkles, Star, ThumbsDown, ThumbsUp, X} from 'lucide-react';
import {api, dayLabel, daysUntil, type Deadline, type Notice, type NoticeFeed, type User} from '../api';

type Scope = 'for_me' | 'all' | 'filtered' | 'starred' | 'deadlines';
type Meta = {review?: {reviewed: number; pending: number; llm: {available: boolean; model: string}}; tags: string[]; crawler: {running: boolean; finished: string}; sources: {id: string; name: string; dept: string; url: string; run?: {status: string; found: number; finished: string; message: string}}[]};
const SCOPES: {id: Scope; label: string}[] = [
  {id: 'for_me', label: '为你筛选'}, {id: 'all', label: '全部'}, {id: 'filtered', label: '已过滤'}, {id: 'starred', label: '收藏'}, {id: 'deadlines', label: '截止提醒'}];

function readQuery() {
  const q = new URLSearchParams(location.search);
  const view = q.get('view') === 'deadlines' ? 'deadlines' : (q.get('scope') as Scope) || 'for_me';
  return {scope: SCOPES.some(s => s.id === view) ? view : 'for_me' as Scope, tag: q.get('tag') || ''};
}

export default function Notices({user, llm, canSchedule = false}: {user: User; llm: boolean; canSchedule?: boolean}) {
  const init = readQuery();
  const [scope, setScope] = useState<Scope>(init.scope);
  const [tag, setTag] = useState(init.tag);
  const [source, setSource] = useState('');
  const [q, setQ] = useState('');
  const [feed, setFeed] = useState<NoticeFeed>();
  const [more, setMore] = useState<Notice[]>([]);
  const [deadlines, setDeadlines] = useState<Deadline[]>();
  const [meta, setMeta] = useState<Meta>();
  const [open, setOpen] = useState<string>();
  const [toast, setToast] = useState('');
  const [loading, setLoading] = useState(false);
  const [scheduled, setScheduled] = useState<Set<string>>(new Set());
  useEffect(() => { if (canSchedule) api<{ids: string[]}>('/schedule/notices').then(r => setScheduled(new Set(r.ids))).catch(() => {}); }, [canSchedule]);
  async function toggleSchedule(n: Notice) {
    try {
      if (scheduled.has(n.id)) { await api('/schedule/from-notice/' + n.id, 'DELETE'); scheduled.delete(n.id); setToast('已从日程移除'); }
      else { await api('/schedule/from-notice', 'POST', {notice_id: n.id}); scheduled.add(n.id); setToast('已把这条通知的时间加入日程'); }
      setScheduled(new Set(scheduled));
    } catch (e) { setToast((e as Error).message); }
  }

  const params = useMemo(() => {
    const p: Record<string, string> = {scope: scope === 'starred' ? 'all' : scope, limit: '30'};
    if (scope === 'starred') p.starred = 'true';
    if (tag) p.tag = tag; if (source) p.source = source; if (q.trim()) p.q = q.trim();
    return p;
  }, [scope, tag, source, q]);

  async function load() {
    setLoading(true);
    try {
      if (scope === 'deadlines') setDeadlines(await api('/notices/deadlines?days=60'));
      else { setFeed(await api('/notices?' + new URLSearchParams(params))); setMore([]); }
    } finally { setLoading(false); }
  }
  useEffect(() => { const t = setTimeout(load, q ? 250 : 0); return () => clearTimeout(t); }, [params, scope]);
  useEffect(() => { api<Meta>('/notices/meta').then(setMeta).catch(() => {}); }, []);
  useEffect(() => { if (!toast) return; const t = setTimeout(() => setToast(''), 4000); return () => clearTimeout(t); }, [toast]);
  useEffect(() => {
    const url = new URL(location.href);
    url.search = scope === 'for_me' && !tag ? '' : new URLSearchParams({...(scope === 'deadlines' ? {view: 'deadlines'} : scope !== 'for_me' ? {scope} : {}), ...(tag ? {tag} : {})}).toString();
    history.replaceState(null, '', url);
  }, [scope, tag]);

  async function refresh() {
    try { const r = await api<{message: string}>('/notices/refresh', 'POST'); setToast(r.message); setTimeout(() => { load(); api<Meta>('/notices/meta').then(setMeta); }, 20000); }
    catch (e) { setToast((e as Error).message); }
  }
  async function star(n: Notice) {
    const updated = await api<Notice>(`/notices/${n.id}/state`, 'POST', {starred: !n.starred});
    const patch = (list: Notice[]) => list.map(i => i.id === n.id ? {...i, starred: updated.starred} : i);
    setFeed(f => f && {...f, items: patch(f.items)}); setMore(patch);
    setToast(updated.starred ? '已收藏' : '已取消收藏');
  }
  async function loadMore() {
    if (!feed) return;
    const r = await api<NoticeFeed>('/notices?' + new URLSearchParams({...params, offset: String(feed.items.length + more.length)}));
    setMore(m => [...m, ...r.items]);
  }

  const items = feed ? [...feed.items, ...more] : [];
  const failed = meta?.sources.filter(s => s.run?.status === 'failed').length ?? 0;
  const lastRun = meta?.sources.map(s => s.run?.finished || '').sort().pop();

  return <div className="sp-page">
    <header className="sp-page-head">
      <div>
        <h1>校园通知</h1>
        <p>汇集 {meta?.sources.length ?? '…'} 个部门官网栏目{lastRun ? ` · 上次更新 ${new Date(lastRun).toLocaleString('zh-CN', {month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit'})}` : ''}{failed ? ` · ${failed} 个栏目暂时抓取失败` : ''}{meta?.review ? (meta.review.llm.available ? ` · 规则打分 + 大模型复核（已复核 ${meta.review.reviewed} 条）` : ' · 仅规则打分（配置大模型后自动复核拿不准的通知）') : ''}</p>
      </div>
      <div className="sp-actions">
        <a className="sp-btn" href="/api/notices/calendar.ics"><CalendarPlus size={16}/>导入日历</a>
        <button className="sp-btn" onClick={refresh} disabled={meta?.crawler.running}><RefreshCw size={16} className={meta?.crawler.running ? 'sp-spin' : ''}/>{meta?.crawler.running ? '抓取中' : '刷新'}</button>
      </div>
    </header>

    <div className="sp-toolbar">
      <div className="sp-tabs" role="tablist">
        {SCOPES.map(s => <button key={s.id} role="tab" aria-selected={scope === s.id} className={scope === s.id ? 'on' : ''} onClick={() => setScope(s.id)}>
          {s.label}{feed && s.id === 'for_me' ? <em>{feed.counts.for_me}</em> : null}{feed && s.id === 'filtered' ? <em>{feed.counts.filtered}</em> : null}
        </button>)}
      </div>
      {scope !== 'deadlines' && <div className="sp-search">
        <Search size={16}/><input value={q} onChange={e => setQ(e.target.value)} placeholder="搜索标题和正文，如 奖学金、选课"/>
        <select value={source} onChange={e => setSource(e.target.value)} aria-label="来源"><option value="">全部来源</option>
          {meta?.sources.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</select>
      </div>}
    </div>

    {scope === 'filtered' && <div className="sp-explain"><Filter size={16}/>这些通知被判断为面向教职工（采购、招聘、职称、项目申报等），或与你的身份、年级、校区关系不大。觉得误判可以点开标记“有用”。</div>}

    {scope !== 'deadlines' && feed && Object.keys(feed.tags).length > 0 && <div className="sp-chips">
      <button className={!tag ? 'on' : ''} onClick={() => setTag('')}>全部分类</button>
      {(meta?.tags || Object.keys(feed.tags)).filter(t => feed.tags[t] || t === tag).map(t =>
        <button key={t} className={tag === t ? 'on' : ''} onClick={() => setTag(tag === t ? '' : t)}>{t}<em>{feed.tags[t] || 0}</em></button>)}
    </div>}

    {scope === 'deadlines' ? <DeadlineList items={deadlines} open={setOpen}/> :
      <>
        {loading && !feed ? <div className="sp-loading"><LoaderCircle className="sp-spin"/>正在加载…</div> :
          items.length === 0 ? <div className="sp-empty"><h3>{scope === 'starred' ? '还没有收藏' : '没有匹配的通知'}</h3><p>{scope === 'for_me' ? '可以切换到「全部」看看，或在「我的」里完善身份信息。首次启动时抓取需要一两分钟。' : '换个关键词或分类试试。'}</p></div> :
            <div className="sp-notice-list">{items.map(n => <NoticeCard key={n.id} n={n} onOpen={() => setOpen(n.id)} onStar={() => star(n)} sched={canSchedule && (n.deadline || n.event_at) ? scheduled.has(n.id) : null} onSchedule={() => toggleSchedule(n)}/>)}</div>}
        {feed && items.length < feed.total && <button className="sp-btn block ghost" onClick={loadMore}>加载更多（还有 {feed.total - items.length} 条）</button>}
      </>}

    {open && <NoticeDrawer id={open} llm={llm} canSchedule={canSchedule} sched={scheduled.has(open)} onSchedule={toggleSchedule} close={() => setOpen(undefined)} onChange={load} notify={setToast}/>}
    {toast && <div className="sp-toast" role="status">{toast}</div>}
  </div>;
}

function NoticeCard({n, onOpen, onStar, sched, onSchedule}: {n: Notice; onOpen: () => void; onStar: () => void; sched: boolean | null; onSchedule: () => void}) {
  const due = n.deadline && daysUntil(n.deadline) >= 0 ? n.deadline : '';
  const why = n.reasons.filter(r => r.delta && r.kind !== 'source').sort((a, b) => Math.abs(b.delta) - Math.abs(a.delta)).slice(0, 3);
  return <article className={'sp-notice' + (n.read ? ' read' : '') + (n.for_me ? '' : ' dim')}>
    <button className="sp-notice-main" onClick={onOpen}>
      <div className="sp-notice-meta">
        <span className={'sp-src src-' + n.source.split('-')[0]}>{n.dept || n.source_name}</span>
        <span>{n.published || '日期待补充'}</span>
        {n.audience === 'staff' && <span className="sp-badge gray">教职工</span>}
        {due && <span className={'sp-badge ' + (daysUntil(due) <= 3 ? 'red' : 'amber')}>截止 {dayLabel(due).split(' · ')[0]}</span>}
        {!due && n.event_at && daysUntil(n.event_at) >= 0 && <span className="sp-badge blue">活动 {dayLabel(n.event_at).split(' · ')[0]}</span>}
      </div>
      <h3>{n.title}</h3>
      {n.summary && <p>{n.summary}</p>}
      <div className="sp-notice-foot">
        {n.tags.map(t => <i key={t} className="sp-tag">{t}</i>)}
        <span className="sp-why">{why.map((r, i) => <span key={i} className={r.delta > 0 ? 'plus' : 'minus'}>{r.text}</span>)}</span>
      </div>
    </button>
    <div className="sp-notice-side">
      <span className={'sp-ring' + (n.score >= 70 ? ' high' : '')} style={{'--v': n.score} as React.CSSProperties} title="与你的相关度（0–100）"><b>{n.score}</b></span>
      <div className="sp-notice-acts">
        {sched !== null && <button className={'sp-icon' + (sched ? ' on' : '')} onClick={onSchedule} title={sched ? '已加入日程，点击移除' : '把截止/活动时间加入日程'} aria-label={sched ? '从日程移除' : '加入日程'}>{sched ? <CalendarCheck size={17}/> : <CalendarPlus size={17}/>}</button>}
        <button className={'sp-icon' + (n.starred ? ' on' : '')} onClick={onStar} aria-label={n.starred ? '取消收藏' : '收藏'}><Star size={17}/></button>
        <a className="sp-icon" href={n.url} target="_blank" rel="noreferrer" aria-label="打开原文"><ExternalLink size={16}/></a>
      </div>
    </div>
  </article>;
}

function DeadlineList({items, open}: {items?: Deadline[]; open: (id: string) => void}) {
  if (!items) return <div className="sp-loading"><LoaderCircle className="sp-spin"/>正在加载…</div>;
  if (!items.length) return <div className="sp-empty"><h3>60 天内没有识别到截止日期</h3><p>系统从通知正文中识别“截止”“前提交”“报名时间…至…”等表述。收藏的通知也会进入这里，可导入手机日历提前一天提醒。</p></div>;
  const groups = items.reduce<Record<string, Deadline[]>>((acc, d) => { const k = d.due.slice(0, 7); (acc[k] ||= []).push(d); return acc; }, {});
  return <div className="sp-deadlines">{Object.entries(groups).map(([month, list]) => <section key={month}>
    <h3>{Number(month.slice(5))} 月</h3>
    {list.map(d => <button key={d.id + d.due_kind} className={'sp-deadline' + (daysUntil(d.due) <= 3 ? ' urgent' : '')} onClick={() => open(d.id)}>
      <span className="sp-date"><b>{Number(d.due.slice(8))}</b><small>{dayLabel(d.due).split(' · ')[1]}</small></span>
      <span><small>{d.due_kind === 'deadline' ? '截止' : '活动'} · {d.source_name}</small><strong>{d.title}</strong></span>
    </button>)}
  </section>)}</div>;
}

function NoticeDrawer({id, llm, canSchedule, sched, onSchedule, close, onChange, notify}: {id: string; llm: boolean; canSchedule: boolean; sched: boolean; onSchedule: (n: Notice) => void; close: () => void; onChange: () => void; notify: (s: string) => void}) {
  const [n, setN] = useState<Notice>();
  const [summary, setSummary] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => { api<Notice>('/notices/' + id).then(d => { setN(d); setSummary(d.ai_summary || ''); }); }, [id]);
  useEffect(() => { const k = (e: KeyboardEvent) => e.key === 'Escape' && close(); window.addEventListener('keydown', k); return () => window.removeEventListener('keydown', k); }, [close]);
  async function feedback(v: string) {
    const d = await api<Notice>(`/notices/${id}/state`, 'POST', {feedback: n?.feedback === v ? '' : v});
    setN(x => x && {...x, feedback: d.feedback, for_me: d.for_me}); onChange();
    notify(d.feedback === 'useful' ? '已标记有用，会保留在“为你筛选”里' : d.feedback === 'irrelevant' ? '已标记无关，不再出现在“为你筛选”' : '已取消标记');
  }
  async function aiSummary() {
    setBusy(true);
    try { setSummary((await api<{text: string}>(`/notices/${id}/summary`, 'POST')).text); } catch (e) { notify((e as Error).message); } finally { setBusy(false); }
  }
  const paragraphs = (n?.content || n?.summary || '').split(/(?<=[。！？；])\s*|\s{2,}/).reduce<string[]>((acc, s) => {
    if (!s.trim()) return acc; const last = acc[acc.length - 1];
    if (last && last.length < 90) acc[acc.length - 1] = last + s; else acc.push(s); return acc;
  }, []);
  return <div className="sp-drawer-wrap" onMouseDown={e => e.target === e.currentTarget && close()}>
    <aside className="sp-drawer" role="dialog" aria-modal="true" aria-label="通知详情">
      <header><span className="sp-muted">{n?.source_name}</span><button className="sp-icon" onClick={close} aria-label="关闭"><X size={18}/></button></header>
      {!n ? <div className="sp-loading"><LoaderCircle className="sp-spin"/></div> : <div className="sp-drawer-body">
        <h2>{n.title}</h2>
        <div className="sp-notice-meta"><span>{n.published || '日期待补充'}</span>{n.deadline && <span className="sp-badge red">截止 {dayLabel(n.deadline)}</span>}{n.event_at && <span className="sp-badge blue">活动 {dayLabel(n.event_at)}</span>}</div>
        <section className="sp-why-box">
          <h4>为什么{n.for_me ? '推荐给你' : '被过滤'}？相关度 {n.score}</h4>
          <ul><li><span>基础分{n.reasons.length ? '' : '（没有明显的学生或教职工信号）'}</span><b>50</b></li>
            {n.reasons.map((r, i) => <li key={i} className={r.kind === 'llm' ? 'llm' : ''}><span>{r.kind === 'llm' && <Sparkles size={13}/>}{r.text}</span><b className={r.delta >= 0 ? 'plus' : 'minus'}>{r.delta > 0 ? '+' : ''}{r.delta}</b></li>)}
            <li className="total"><span>合计（≥ 55 且非教职工通知会推荐给你）</span><b>{n.score}</b></li></ul>
          <div className="sp-feedback"><button className={n.feedback === 'useful' ? 'on' : ''} onClick={() => feedback('useful')}><ThumbsUp size={15}/>有用</button><button className={n.feedback === 'irrelevant' ? 'on' : ''} onClick={() => feedback('irrelevant')}><ThumbsDown size={15}/>与我无关</button></div>
        </section>
        {(summary || llm) && <section className="sp-ai-box">
          <h4><Sparkles size={15}/>AI 要点</h4>
          {summary ? <div className="sp-pre">{summary}</div> : <button className="sp-btn" onClick={aiSummary} disabled={busy}>{busy ? '生成中…' : '生成要点（谁、做什么、何时截止）'}</button>}
        </section>}
        <section className="sp-content">{paragraphs.length ? paragraphs.map((p, i) => <p key={i}>{p}</p>) : <p className="sp-muted">正文需要到原网页查看（可能是公众号文章或外部链接）。</p>}</section>
        {!!n.attachments?.length && <section className="sp-attach"><h4><Paperclip size={15}/>附件</h4>{n.attachments.map(a => <a key={a.url} href={a.url} target="_blank" rel="noreferrer">{a.name}</a>)}</section>}
        <div className="sp-drawer-acts">
          {canSchedule && (n.deadline || n.event_at) && <button className={'sp-btn block' + (sched ? ' primary' : '')} onClick={() => onSchedule(n)}><CalendarCheck size={16}/>{sched ? '已加入日程（点击移除）' : '把时间点加入日程'}</button>}
          <a className="sp-btn primary block" href={n.url} target="_blank" rel="noreferrer"><ExternalLink size={16}/>查看官网原文</a>
        </div>
      </div>}
    </aside>
  </div>;
}
