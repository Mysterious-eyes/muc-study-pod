import {useEffect, useState, type ReactNode} from 'react';
import {ArrowRight, BookOpen, CalendarClock, Cloud, CreditCard, CloudDrizzle, CloudFog, CloudLightning, CloudRain, CloudSnow, CloudSun, Filter,
  GraduationCap, Megaphone, Moon, Send, Shirt, Sparkles, Sun, Wifi, Wind, Zap} from 'lucide-react';
import {api, dayLabel, daysUntil, profileText, type Deadline, type Notice, type Platform, type User, type Weather} from '../api';
import type {Nav} from '../App';

type Brief = {text: string; parts: {notices?: {new_notices: Notice[]; deadlines: Deadline[]; counts: {all: number; for_me: number; filtered: number}};
  papers?: {reading: {id: string; title: string; read_page?: number}[]; to_read: {id: string; title: string}[]; directions: string[]};
  schedule?: {overdue: Sched[]; upcoming: Sched[]};
  utilities?: {network: {linked: boolean; status: string; balance?: number | null; used: string; free_left_gb?: number | null; remain: string; package: string; updated: string};
    power: {kwh?: number | null; last: {kwh: number; at: string} | null; low: boolean; estimate: {daily: number; days_left: number | null} | null; room: string; auto: boolean};
    ecard: {balance?: number | null; expense?: number | null}}}};
type Sched = {id: string; title: string; due: string; time: string; kind: string; origin: string; url: string; note?: string};
const KIND: Record<string, string> = {class: '课程', todo: '待办', homework: '作业', exam: '考试', paper: '读论文', notice: '截止', event: '活动'};
const ICONS: Record<string, typeof Sun> = {sun: Sun, 'sun-cloud': CloudSun, 'cloud-sun': CloudSun, cloud: Cloud, fog: CloudFog, drizzle: CloudDrizzle,
  rain: CloudRain, snow: CloudSnow, storm: CloudLightning};
const isoToday = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };

export default function Home({user, nav, platform, bell}: {user: User; nav: Nav; platform?: Platform; bell?: ReactNode}) {
  const [brief, setBrief] = useState<Brief>();
  const [ask, setAsk] = useState('');
  const [suggest, setSuggest] = useState<string[]>([]);
  const [weather, setWeather] = useState<Weather>();
  useEffect(() => {
    api<Brief>('/agent/brief').then(setBrief).catch(() => {});
    if (platform?.modules.some(m => m.id === 'weather')) api<Weather>('/weather').then(setWeather).catch(() => {});
    api<{items: string[]}>('/agent/suggestions').then(r => setSuggest(r.items)).catch(() => {});
  }, [platform]);
  const n = brief?.parts.notices;
  const u = brief?.parts.utilities;
  const p = brief?.parts.papers;
  const sc = brief?.parts.schedule;
  const hour = new Date().getHours();
  const hello = hour < 11 ? '早上好' : hour < 14 ? '中午好' : hour < 18 ? '下午好' : '晚上好';
  const today = new Date().toLocaleDateString('zh-CN', {month: 'long', day: 'numeric', weekday: 'long'});
  const go = (q: string) => q.trim() && nav('/agent', {q: q.trim()});

  return <div className="sp-page sp-home">
    <section className="sp-hero">
      <div className="sp-hero-text">
        <div className="sp-hero-top"><span className="sp-chip light">{today}</span>
          <span className="sp-hero-tools">{bell}<button className="sp-hero-me" onClick={() => nav('/me')} aria-label="我的">{user.display.slice(0, 1)}</button></span></div>
        <h1>{hello}，{user.display}</h1>
        <p>{profileText(user.profile) ? `${profileText(user.profile)} · ` : ''}{n ? `近 7 天有 ${n.new_notices.length} 条值得看的新通知` : '正在整理今天的校园动态…'}{n && n.counts.filtered ? `，已帮你挡掉 ${n.counts.filtered} 条教职工公告` : ''}。</p>
        <form className="sp-hero-ask" onSubmit={e => { e.preventDefault(); go(ask); }}>
          <Sparkles size={18}/>
          <input value={ask} onChange={e => setAsk(e.target.value)} placeholder="问问校园智能体：这周有哪些截止日期？"/>
          <button className="sp-btn primary" aria-label="发送"><Send size={16}/></button>
        </form>
        <div className="sp-suggest">{suggest.slice(0, 4).map(s => <button key={s} onClick={() => go(s)}>{s}</button>)}</div>
      </div>
      <div className="sp-hero-stats">
        <button onClick={() => nav('/notices')}><Megaphone size={18}/><strong>{n?.counts.for_me ?? '–'}</strong><span>为你筛选的通知</span></button>
        <button onClick={() => nav('/notices', {scope: 'filtered'})}><Filter size={18}/><strong>{n?.counts.filtered ?? '–'}</strong><span>已过滤的教职工公告</span></button>
        <button onClick={() => nav(sc ? '/schedule' : '/notices', sc ? undefined : {view: 'deadlines'})}><CalendarClock size={18}/><strong>{sc ? sc.upcoming.length : n?.deadlines.length ?? '–'}</strong><span>{sc ? (sc.upcoming.some(d => d.kind === 'class') ? `7 天内的日程（含 ${sc.upcoming.filter(d => d.kind === 'class').length} 节课）` : '7 天内的日程') : '10 天内的时间节点'}</span></button>
      </div>
    </section>

    <div className="sp-grid">
      {weather && <WeatherCard w={weather}/>}
      {u && <section className="sp-panel sp-fees-mini">
        <header><h2><Zap size={18}/>生活舱</h2><button className="sp-link" onClick={() => nav('/life')}>详情 <ArrowRight size={14}/></button></header>
        <button className="sp-fee" onClick={() => nav('/life')}><Wifi size={18}/>
          {u.network.balance !== undefined && u.network.balance !== null ? <span><b>{u.network.balance.toFixed(2)} 元</b><small>{u.network.free_left_gb != null ? `免费额度剩 ${u.network.free_left_gb} GB` : u.network.used ? `本期已用 ${u.network.used}` : '校园网余额'}{u.network.remain ? ` · 流量包剩 ${u.network.remain}` : ''}</small></span>
            : <span><b>{u.network.linked ? '待查询' : '未绑定'}</b><small>{u.network.linked ? '打开详情查询校园网' : '绑定校园账号后自动查询'}</small></span>}</button>
        <button className={'sp-fee' + (u.power.low || (u.power.kwh != null && u.power.kwh < 20) ? ' low' : '')} onClick={() => nav('/life')}><Zap size={18}/>
          {u.power.kwh != null || u.power.last ? <span><b>{u.power.kwh ?? u.power.last!.kwh} 度</b><small>{u.power.estimate?.days_left != null ? `约还能用 ${u.power.estimate.days_left} 天` : `宿舍 ${u.power.room || ''}`}</small></span>
            : <span><b>{u.power.room ? '待查询' : '设置宿舍'}</b><small>{u.power.room ? `宿舍 ${u.power.room}` : '丰台校区可自动查询剩余电量'}</small></span>}</button>
        {u.ecard.balance != null && <button className="sp-fee" onClick={() => nav('/life')}><CreditCard size={18}/>
          <span><b>{u.ecard.balance.toFixed(2)} 元</b><small>校园卡 · 本月消费 {(u.ecard.expense ?? 0).toFixed(2)} 元</small></span></button>}
      </section>}
      <section className="sp-panel span-2">
        <header><h2><Megaphone size={18}/>值得关注</h2><button className="sp-link" onClick={() => nav('/notices')}>全部通知 <ArrowRight size={14}/></button></header>
        {!n ? <Skeleton rows={4}/> : n.new_notices.length === 0 ? <p className="sp-empty-line">近 7 天没有新的、与你相关的通知。</p> :
          <ul className="sp-mini-list">{n.new_notices.map(i => <li key={i.id}>
            <a href={i.url} target="_blank" rel="noreferrer"><strong>{i.title}</strong>
              <span>{i.source_name} · {i.published || '日期待补充'}{i.tags.map(t => <i key={t} className="sp-tag">{t}</i>)}</span></a>
            <b className="sp-score" title="与你的相关度">{i.score}</b>
          </li>)}</ul>}
      </section>

      <section className="sp-panel">
        <header><h2><CalendarClock size={18}/>{sc ? '近期日程' : '即将截止'}</h2><button className="sp-link" onClick={() => nav(sc ? '/schedule' : '/notices', sc ? undefined : {view: 'deadlines'})}>日历 <ArrowRight size={14}/></button></header>
        {sc && (() => { const today = sc.upcoming.filter(d => d.kind === 'class' && d.due === isoToday());
          return today.length > 0 && <div className="sp-today-classes"><small><GraduationCap size={14}/>今天的课</small>
            {today.map(c => <span key={c.id}><b>{c.title}</b>{c.note}</span>)}</div>; })()}
        {sc ? (sc.upcoming.filter(d => d.kind !== 'class').length + sc.overdue.length === 0 ? <p className="sp-empty-line">7 天内没有课以外的安排。可以对智能体说“提醒我周五交作业”，或收藏带截止日期的通知。</p> :
          <ol className="sp-timeline">
            {sc.overdue.slice(0, 2).map(d => <li key={d.id} className="urgent"><time>已逾期 · {dayLabel(d.due).split(' · ')[0]}</time><a href="/schedule" onClick={e => { e.preventDefault(); nav('/schedule'); }}>{KIND[d.kind] || '待办'} · {d.title}</a></li>)}
            {sc.upcoming.filter(d => d.kind !== 'class').slice(0, 5).map(d => <li key={d.id} className={daysUntil(d.due) <= 2 ? 'urgent' : ''}><time>{dayLabel(d.due)}{d.time ? ' ' + d.time : ''}</time>
              <a href={d.url || '/schedule'} target={d.url ? '_blank' : undefined} rel="noreferrer" onClick={e => { if (!d.url) { e.preventDefault(); nav('/schedule'); } }}>{KIND[d.kind] || '待办'} · {d.title}</a></li>)}
          </ol>) : !n ? <Skeleton rows={3}/> : n.deadlines.length === 0 ? <p className="sp-empty-line">10 天内没有识别到截止日期。收藏关心的通知，它们的时间会出现在这里。</p> :
          <ol className="sp-timeline">{n.deadlines.map(d => <li key={d.id + d.due_kind} className={daysUntil(d.due) <= 2 ? 'urgent' : ''}>
            <time>{dayLabel(d.due)}</time><a href={d.url} target="_blank" rel="noreferrer">{d.due_kind === 'deadline' ? '截止 · ' : '活动 · '}{d.title}</a></li>)}</ol>}
      </section>

      {platform?.modules.some(m => m.id === 'papers') && <section className="sp-panel span-3 sp-reading">
        <header><h2><BookOpen size={18}/>论文研读</h2><button className="sp-link" onClick={() => nav('/papers')}>打开工作台 <ArrowRight size={14}/></button></header>
        {!p ? <Skeleton rows={2}/> : p.reading.length || p.to_read.length ? <div className="sp-reading-row">
          {p.reading.slice(0, 1).map(r => <button key={r.id} className="sp-continue" onClick={() => nav('/papers')}><small>继续读{r.read_page ? ` · 第 ${r.read_page} 页` : ''}</small><strong>{r.title}</strong></button>)}
          {p.to_read.slice(0, 3).map(r => <button key={r.id} className="sp-continue ghost" onClick={() => nav('/papers')}><small>待读</small><strong>{r.title}</strong></button>)}
        </div> : <div className="sp-reading-empty"><p>还没有论文。设置一个研究方向，每天会推荐值得读的论文；也可以导入 PDF 直接精读、划词翻译、做笔记。</p>
          <button className="sp-btn primary" onClick={() => nav('/papers')}>开始设置研究方向</button></div>}
      </section>}
    </div>
  </div>;
}

function WeatherCard({w}: {w: Weather}) {
  if (!w.ok) return <section className="sp-panel span-2 sp-weather off"><header><h2><CloudSun size={18}/>天气</h2></header><p className="sp-empty-line">{w.message || '暂时取不到天气'}</p></section>;
  const Icon = !w.now.is_day && (w.now.icon === 'sun' || w.now.icon === 'sun-cloud') ? Moon : ICONS[w.now.icon] || Cloud;
  const today = w.days[0];
  return <section className="sp-panel span-2 sp-weather">
    <div className="sp-w-now">
      <Icon size={44} strokeWidth={1.5}/>
      <div><strong>{w.now.temp}°</strong><span>{w.now.text} · 体感 {w.now.feels}°</span>
        <small>{w.place}{today ? ` · 今天 ${Math.round(today.min)}~${Math.round(today.max)}°` : ''}</small>
        <small>湿度 {w.now.humidity}% · <Wind size={11}/> {w.now.wind_level} 级风</small></div>
      {w.aqi && <span className={'sp-aqi a-' + w.aqi.slug} title={w.aqi.advice}>AQI {w.aqi.value}<b>{w.aqi.level}</b></span>}
    </div>
    <div className="sp-w-dress"><span className="sp-w-level"><Shirt size={15}/>{w.dress.level}</span><p>{w.dress.wear}</p>
      {w.dress.tips.length > 0 && <ul>{w.dress.tips.map(t => <li key={t}>{t}</li>)}</ul>}</div>
    <ol className="sp-w-days">{w.days.slice(1, 4).map(d => { const DI = ICONS[d.icon] || Cloud; return <li key={d.date}>
      <small>{dayLabel(d.date).split(' · ')[1] || d.date.slice(5)}</small><DI size={18}/><span>{Math.round(d.min)}~{Math.round(d.max)}°</span>{d.rain_prob >= 30 && <em>{d.rain_prob}%</em>}</li>; })}</ol>
    <p className="sp-w-src">{w.stale ? '天气服务暂时连不上，显示的是上次结果 · ' : ''}数据：Open-Meteo，按国标折算 AQI</p>
  </section>;
}

function Skeleton({rows}: {rows: number}) {
  return <div className="sp-skeleton">{Array.from({length: rows}, (_, i) => <span key={i} style={{width: `${90 - i * 12}%`}}/>)}</div>;
}
