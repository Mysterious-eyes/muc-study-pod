import {useEffect, useMemo, useState} from 'react';
import type {CSSProperties} from 'react';
import {CalendarPlus, ChevronLeft, ChevronRight, ExternalLink, GraduationCap, LoaderCircle, Plus, RefreshCw, Trash2} from 'lucide-react';
import {api, dayLabel, type User} from '../api';
import type {Nav} from '../App';

export type SItem = {id: string; title: string; due: string; time: string; kind: string; note: string; url: string; notice_id: string; done: number; origin: 'mine' | 'notice'};
const KIND: Record<string, string> = {class: '课程', todo: '待办', homework: '作业', exam: '考试', paper: '读论文', notice: '通知截止', event: '活动'};
type Timetable = {term: {name: string; start: string; end: string} | null; courses: {code: string; name: string; when: string; room: string; teacher: string}[]; synced: string | null; message: string};
const WEEK = ['一', '二', '三', '四', '五', '六', '日'];
const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const todayIso = () => iso(new Date());

function gridOf(month: Date) {
  const first = new Date(month.getFullYear(), month.getMonth(), 1);
  const start = new Date(first); start.setDate(1 - ((first.getDay() + 6) % 7));
  return Array.from({length: 42}, (_, i) => { const d = new Date(start); d.setDate(start.getDate() + i); return d; });
}

export default function Schedule({user, nav}: {user: User; nav: Nav}) {
  const [month, setMonth] = useState(() => { const d = new Date(); return new Date(d.getFullYear(), d.getMonth(), 1); });
  const [selected, setSelected] = useState(todayIso());
  const [items, setItems] = useState<SItem[]>([]);
  const [form, setForm] = useState({title: '', kind: 'todo', time: ''});
  const [error, setError] = useState('');
  const grid = useMemo(() => gridOf(month), [month]);
  const [tt, setTt] = useState<Timetable | null>(null);
  const [syncing, setSyncing] = useState(false);
  useEffect(() => { api<{timetable: Timetable | null}>('/schedule/timetable').then(r => setTt(r.timetable)).catch(() => {}); }, []);

  async function sync() {
    setSyncing(true); setError('');
    try {
      await api('/schedule/timetable/sync', 'POST');
      setTt((await api<{timetable: Timetable | null}>('/schedule/timetable')).timetable);
      await load();
    } catch (err) { setError((err as Error).message); } finally { setSyncing(false); }
  }

  async function load() {
    const r = await api<{items: SItem[]}>(`/schedule?start=${iso(grid[0])}&end=${iso(grid[41])}`);
    setItems(r.items);
  }
  useEffect(() => { load().catch(e => setError(e.message)); }, [grid]);

  const byDay = useMemo(() => items.reduce<Record<string, SItem[]>>((acc, i) => { (acc[i.due] ||= []).push(i); return acc; }, {}), [items]);
  // 不同课程用不同颜色：先按同步到的课表顺序编号，课表里没有的课再按名字排在后面，保证同一门课颜色固定、不同课不撞色
  const courseOrder = useMemo(() => {
    const names = tt?.courses.map(c => c.name) ?? [];
    const extra = [...new Set(items.filter(i => i.kind === 'class').map(i => i.title))].filter(t => !names.includes(t)).sort();
    return [...names, ...extra];
  }, [tt, items]);
  // 每门课一个序号，样式表按序号算出颜色（styles.css 的 .sp-cc），课再多也不重复
  const courseClass = (title: string) => courseOrder.includes(title) ? ' sp-cc' : '';
  const courseStyle = (title: string) => {const n = courseOrder.indexOf(title); return n >= 0 ? {'--cc-i': n} as CSSProperties : undefined;};
  const kindClass = (i: SItem) => 'k-' + i.kind + (i.kind === 'class' ? courseClass(i.title) : '');
  const kindStyle = (i: SItem) => i.kind === 'class' ? courseStyle(i.title) : undefined;
  const today = todayIso();
  const overdue = items.filter(i => i.origin === 'mine' && !i.done && i.due < today && i.kind !== 'class');
  const day = byDay[selected] || [];

  async function add(e: React.FormEvent) {
    e.preventDefault(); setError('');
    try { await api('/schedule', 'POST', {...form, due: selected}); setForm({title: '', kind: form.kind, time: ''}); await load(); }
    catch (err) { setError((err as Error).message); }
  }
  async function toggle(i: SItem) { await api(`/schedule/${i.id}`, 'PATCH', {done: !i.done}); load(); }
  async function remove(i: SItem) { await api(`/schedule/${i.id}`, 'DELETE'); load(); }
  async function adopt(i: SItem) {
    try { await api('/schedule', 'POST', {title: i.title, due: i.due, kind: 'notice', url: i.url, notice_id: i.notice_id, note: i.note}); load(); }
    catch (err) { setError((err as Error).message); }
  }
  const shift = (n: number) => setMonth(new Date(month.getFullYear(), month.getMonth() + n, 1));

  return <div className="sp-page sp-schedule">
    <header className="sp-page-head">
      <div><h1>日程中心</h1><p>课表、自己的待办、作业、考试，和通知里识别出的截止日期，放在同一个日历里。也可以对智能体说“提醒我周五交作业”。</p></div>
      <div className="sp-actions">
        {user.campus ? <button className="sp-btn" onClick={sync} disabled={syncing}>{syncing ? <LoaderCircle size={16} className="sp-spin"/> : <RefreshCw size={16}/>}同步课表</button>
          : <button className="sp-btn" onClick={() => nav('/me')}><GraduationCap size={16}/>绑定校园账号以同步课表</button>}
        <a className="sp-btn" href="/api/schedule/calendar.ics"><CalendarPlus size={16}/>导入手机日历</a></div>
    </header>
    {error && <div className="sp-alert" role="alert">{error}</div>}
    {tt && (tt.synced ? <p className="sp-tt-line"><GraduationCap size={15}/>{tt.term?.name} · 已同步 {tt.courses.length} 门课：{tt.courses.map(c => <span key={c.code + c.name} className={'sp-course' + courseClass(c.name)} style={courseStyle(c.name)}>{c.name}</span>)}
      <span>（{new Date(tt.synced).toLocaleString('zh-CN', {month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit'})} 从研究生教育管理系统同步）</span></p>
      : tt.message ? <p className="sp-tt-line warn"><GraduationCap size={15}/>课表还没同步：{tt.message}</p> : null)}
    <div className="sp-cal-wrap">
      <section className="sp-panel sp-cal">
        <header>
          <h2>{month.getFullYear()} 年 {month.getMonth() + 1} 月</h2>
          <div className="sp-actions">
            <button className="sp-icon" onClick={() => shift(-1)} aria-label="上个月"><ChevronLeft size={18}/></button>
            <button className="sp-btn ghost" onClick={() => { const d = new Date(); setMonth(new Date(d.getFullYear(), d.getMonth(), 1)); setSelected(todayIso()); }}>今天</button>
            <button className="sp-icon" onClick={() => shift(1)} aria-label="下个月"><ChevronRight size={18}/></button>
          </div>
        </header>
        <div className="sp-cal-grid">
          {WEEK.map(w => <span key={w} className="sp-cal-week">周{w}</span>)}
          {grid.map(d => {
            const k = iso(d); const list = byDay[k] || [];
            return <button key={k} className={'sp-cal-day' + (d.getMonth() !== month.getMonth() ? ' out' : '') + (k === today ? ' today' : '') + (k === selected ? ' on' : '')}
              onClick={() => setSelected(k)} aria-label={`${d.getMonth() + 1}月${d.getDate()}日，${list.length} 项`}>
              <b>{d.getDate()}</b>
              {list.slice(0, 3).map(i => <i key={i.id} className={kindClass(i) + (i.done ? ' done' : '')} style={kindStyle(i)} title={(i.time ? i.time + ' ' : '') + i.title + (i.note ? ' · ' + i.note : '')}>{i.title}</i>)}
              {list.length > 3 && <em>+{list.length - 3}</em>}
            </button>;
          })}
        </div>
      </section>

      <aside className="sp-cal-side">
        <section className="sp-panel">
          <header><h2>{dayLabel(selected)}</h2></header>
          {day.length === 0 ? <p className="sp-empty-line">这天还没有安排。</p> :
            <ul className="sp-day-list">{day.map(i => <li key={i.id} className={i.done ? 'done' : ''}>
              {i.origin === 'mine' && i.kind !== 'class' ? <input type="checkbox" checked={!!i.done} onChange={() => toggle(i)} aria-label="完成"/> : <span className={'sp-dot ' + kindClass(i)} style={kindStyle(i)}/>}
              <div><strong>{i.title}</strong><small><span className={'sp-kind ' + kindClass(i)} style={kindStyle(i)}>{KIND[i.kind] || '待办'}</span>{i.time && ` ${i.time}`}{i.note && ` · ${i.note}`}</small></div>
              <span className="sp-day-acts">
                {i.url && <a className="sp-icon" href={i.url} target="_blank" rel="noreferrer" aria-label="原文"><ExternalLink size={15}/></a>}
                {i.origin === 'notice' ? <button className="sp-link" onClick={() => adopt(i)} title="加入后可以勾选完成">加入我的</button>
                  : i.kind === 'class' ? null : <button className="sp-icon" onClick={() => remove(i)} aria-label="删除"><Trash2 size={15}/></button>}
              </span>
            </li>)}</ul>}
          <form className="sp-add" onSubmit={add}>
            <input value={form.title} onChange={e => setForm({...form, title: e.target.value})} placeholder="添加事项，如：交课程报告" required maxLength={120}/>
            <div className="sp-add-row">
              <select value={form.kind} onChange={e => setForm({...form, kind: e.target.value})} aria-label="类型">
                {['todo', 'homework', 'exam', 'paper'].map(k => <option key={k} value={k}>{KIND[k]}</option>)}</select>
              <input type="time" value={form.time} onChange={e => setForm({...form, time: e.target.value})} aria-label="时间（可选）"/>
              <button className="sp-btn primary"><Plus size={16}/>添加</button>
            </div>
          </form>
        </section>
        {overdue.length > 0 && <section className="sp-panel sp-overdue">
          <header><h2>逾期未完成 · {overdue.length}</h2></header>
          <ul className="sp-day-list">{overdue.map(i => <li key={i.id}><input type="checkbox" checked={false} onChange={() => toggle(i)} aria-label="完成"/>
            <div><strong>{i.title}</strong><small>{dayLabel(i.due)}</small></div></li>)}</ul>
        </section>}
      </aside>
    </div>
  </div>;
}
