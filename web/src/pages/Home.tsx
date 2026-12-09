import {useEffect, useState, type ReactNode} from 'react';
import {ArrowRight, CloudSun, GraduationCap} from 'lucide-react';
import {api, dayLabel, daysUntil, profileText, type Deadline, type Notice, type Platform, type User, type Weather} from '../api';
import type {Nav} from '../App';
import {AstrolabeWeatherSketch, CoatLineIcon, MiniWeatherSketch, StarChartOverlay, StarSpark} from '../components/WeatherSketch';

type Brief = {text: string; parts: {notices?: {new_notices: Notice[]; deadlines: Deadline[]; counts: {all: number; for_me: number; filtered: number}};
  papers?: {reading: {id: string; title: string; read_page?: number}[]; to_read: {id: string; title: string}[]; directions: string[]};
  schedule?: {overdue: Sched[]; upcoming: Sched[]};
  utilities?: {network: {linked: boolean; status: string; balance?: number | null; used: string; free_left_gb?: number | null; remain: string; package: string; updated: string};
    power: {kwh?: number | null; last: {kwh: number; at: string} | null; low: boolean; estimate: {daily: number; days_left: number | null} | null; room: string; auto: boolean};
    ecard: {balance?: number | null; expense?: number | null}}}};
type Sched = {id: string; title: string; due: string; time: string; kind: string; origin: string; url: string; note?: string};
const KIND: Record<string, string> = {class: '课程', todo: '待办', homework: '作业', exam: '考试', paper: '读论文', notice: '截止', event: '活动'};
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
  const hasPapersModule = !!platform?.modules.some(m => m.id === 'papers');

  return <div className="sp-page sp-home">
    <div className="sp-home-board">
      {/* 左主栏：砚墨星穹问候主卡 + 宣纸白生活舱三联卡 + 重点关注通知 */}
      <div className="sp-home-main">
        <section className="sp-hero">
          <StarChartOverlay/>
          <div className="sp-hero-text">
            <div className="sp-hero-top">
              <span className="sp-chip light"><StarSpark size={11}/>{today}</span>
              <span className="sp-hero-tools">
                <span className="sp-hero-ready">{platform?.llm.available ? '规则筛选 + 大模型已接入' : '规则筛选模式'}</span>
                {bell}
                <button className="sp-hero-me" onClick={() => nav('/me')} aria-label="我的">{user.display.slice(0, 1)}</button>
              </span>
            </div>
            <h1>{hello}，{user.display}</h1>
            <p>
              {profileText(user.profile) ? `${profileText(user.profile)} · ` : ''}
              {n ? <>共筛选出 <b className="sp-gold">{n.counts.for_me} 条</b> 学生相关通知（近 7 天新增 {n.new_notices.length} 条）</> : '正在整理今天的校园动态…'}
              {n && n.counts.filtered ? <>，已自动过滤 <b>{n.counts.filtered} 条</b> 采购及教职工行政公告</> : ''}。
            </p>
            <form className="sp-hero-ask" onSubmit={e => { e.preventDefault(); go(ask); }}>
              <span className="sp-ask-star"><StarSpark size={13}/></span>
              <input value={ask} onChange={e => setAsk(e.target.value)} placeholder="向校园智能体提问：查询本周截止通知、课表安排或个人论文库…"/>
              <button className="sp-btn primary" aria-label="检索提问">检索提问</button>
            </form>
            {suggest.length > 0 && <div className="sp-suggest">{suggest.slice(0, 4).map(s => <button key={s} onClick={() => go(s)}>{s}</button>)}</div>}
          </div>

          <div className="sp-hero-stats">
            <button onClick={() => nav('/notices')}>
              <span>为你筛选通知</span>
              <strong>{n?.counts.for_me ?? '–'} <em>条</em></strong>
            </button>
            <button onClick={() => nav('/notices', {scope: 'filtered'})}>
              <span>已过滤行政公告</span>
              <strong>{n?.counts.filtered ?? '–'} <em>条</em></strong>
            </button>
            <button onClick={() => nav(sc ? '/schedule' : '/notices', sc ? undefined : {view: 'deadlines'})}>
              <span>{sc ? (sc.upcoming.some(d => d.kind === 'class') ? `7 天内日程（含 ${sc.upcoming.filter(d => d.kind === 'class').length} 节课）` : '7 天内日程节点') : '10 天内时间节点'}</span>
              <strong className="sp-gold">{sc ? sc.upcoming.length : n?.deadlines.length ?? '–'} <em>项</em></strong>
            </button>
          </div>
        </section>

        {u && <section className="sp-life-tickets" aria-label="生活舱速览">
          <button className="sp-ticket" onClick={() => nav('/life')}>
            <span className="sp-ticket-head">校园网账户</span>
            {u.network.balance !== undefined && u.network.balance !== null
              ? <><b>{u.network.balance.toFixed(2)}<em>元</em></b><small className="ok">{u.network.free_left_gb != null ? `免费流量余 ${u.network.free_left_gb} GB` : u.network.used ? `本期已用 ${u.network.used}` : '校园网余额'}</small></>
              : <><b>{u.network.linked ? '待查询' : '未绑定'}</b><small>{u.network.linked ? '点击查询校园网' : '绑定校园账号后自动查询'}</small></>}
          </button>
          <button className={'sp-ticket' + (u.power.low || (u.power.kwh != null && u.power.kwh < 20) ? ' low' : '')} onClick={() => nav('/life')}>
            <span className="sp-ticket-head">宿舍电量</span>
            {u.power.kwh != null || u.power.last
              ? <><b>{u.power.kwh ?? u.power.last!.kwh}<em>度</em></b><small>{u.power.estimate?.days_left != null ? `预计可用约 ${u.power.estimate.days_left} 天` : `宿舍 ${u.power.room || '状态正常'}`}</small></>
              : <><b>{u.power.room ? '待查询' : '设置宿舍'}</b><small>{u.power.room ? `宿舍 ${u.power.room}` : '丰台校区可自动查询电量'}</small></>}
          </button>
          <button className="sp-ticket" onClick={() => nav('/life')}>
            <span className="sp-ticket-head">校园一卡通</span>
            {u.ecard.balance != null
              ? <><b>{u.ecard.balance.toFixed(2)}<em>元</em></b><small>本月消费 {(u.ecard.expense ?? 0).toFixed(2)} 元</small></>
              : <><b>生活舱</b><small>查看网费 · 电费 · 校园卡 →</small></>}
          </button>
        </section>}

        <section className="sp-panel sp-note-board">
          <header>
            <h2><span className="sp-h-star"><StarSpark size={12}/></span>重点关注通知</h2>
            <button className="sp-link" onClick={() => nav('/notices')}>查看全部 <ArrowRight size={14}/></button>
          </header>
          {!n ? <Skeleton rows={4}/> : n.new_notices.length === 0 ? <p className="sp-empty-line">近 7 天没有新的、与你相关的通知。</p> :
            <ul className="sp-mini-list">{n.new_notices.map(i => <li key={i.id}>
              <a href={i.url} target="_blank" rel="noreferrer">
                <span><em className="sp-note-src">{i.source_name}</em>{i.published || '日期待补充'}{i.tags.map(t => <i key={t} className="sp-tag">{t}</i>)}</span>
                <strong>{i.title}</strong>
              </a>
              <b className={'sp-score' + (i.score >= 75 ? ' high' : '')} title="与你的相关度">{i.score}</b>
            </li>)}</ul>}
        </section>
      </div>

      {/* 右辅栏：书院观象台（星轨浑仪 + 细钢笔线描天气）+ 近期日程与星夜论文入口 */}
      <aside className="sp-home-side">
        {weather && <ObservatoryWeather w={weather}/>}

        <section className="sp-panel sp-side-sched">
          <header>
            <h2>{sc ? '近期日程与课表' : '即将截止'}</h2>
            <button className="sp-link" onClick={() => nav(sc ? '/schedule' : '/notices', sc ? undefined : {view: 'deadlines'})}>完整月历 <ArrowRight size={14}/></button>
          </header>
          {sc && (() => { const todayClasses = sc.upcoming.filter(d => d.kind === 'class' && d.due === isoToday());
            return todayClasses.length > 0 && <div className="sp-today-classes"><small><GraduationCap size={14}/>今日课程</small>
              {todayClasses.map(c => <span key={c.id}><b>{c.title}</b>{c.note}</span>)}</div>; })()}
          {sc ? (sc.upcoming.filter(d => d.kind !== 'class').length + sc.overdue.length === 0 ? <p className="sp-empty-line">7 天内没有课以外的安排。可以对智能体说“提醒我周五交作业”，或收藏带截止日期的通知。</p> :
            <ol className="sp-timeline">
              {sc.overdue.slice(0, 2).map(d => <li key={d.id} className="urgent"><time>已逾期 · {dayLabel(d.due).split(' · ')[0]}</time><a href="/schedule" onClick={e => { e.preventDefault(); nav('/schedule'); }}>{KIND[d.kind] || '待办'} · {d.title}</a></li>)}
              {sc.upcoming.filter(d => d.kind !== 'class').slice(0, 5).map(d => <li key={d.id} className={daysUntil(d.due) <= 2 ? 'urgent' : ''}><time>{dayLabel(d.due)}{d.time ? ' ' + d.time : ''}</time>
                <a href={d.url || '/schedule'} target={d.url ? '_blank' : undefined} rel="noreferrer" onClick={e => { if (!d.url) { e.preventDefault(); nav('/schedule'); } }}>{KIND[d.kind] || '待办'} · {d.title}</a></li>)}
            </ol>) : !n ? <Skeleton rows={3}/> : n.deadlines.length === 0 ? <p className="sp-empty-line">10 天内没有识别到截止日期。收藏关心的通知，它们的时间会出现在这里。</p> :
            <ol className="sp-timeline">{n.deadlines.map(d => <li key={d.id + d.due_kind} className={daysUntil(d.due) <= 2 ? 'urgent' : ''}>
              <time>{dayLabel(d.due)}</time><a href={d.url} target="_blank" rel="noreferrer">{d.due_kind === 'deadline' ? '截止 · ' : '活动 · '}{d.title}</a></li>)}</ol>}

          {hasPapersModule && (
            <button className="sp-paper-bar" onClick={() => nav('/papers')}>
              <span className="sp-paper-bar-title">
                <StarSpark size={12}/>
                <span>
                  知阅 PaperNest · {p && (p.reading.length || p.to_read.length)
                    ? `正在精读 ${p.reading.length} 篇${p.to_read.length ? ` · 待读 ${p.to_read.length} 篇` : ''}`
                    : '论文精读 · 划词翻译 · 专题导图'}
                </span>
              </span>
              <em>进入工作台 →</em>
            </button>
          )}
        </section>
      </aside>
    </div>
  </div>;
}

function ObservatoryWeather({w}: {w: Weather}) {
  if (!w.ok) return <section className="sp-panel sp-weather off"><header><h2><CloudSun size={18}/>观象与实时气象</h2></header><p className="sp-empty-line">{w.message || '暂时取不到天气'}</p></section>;
  const today = w.days[0];
  return <section className="sp-panel sp-weather sp-weather-book">
    <div className="sp-w-book-head">
      <span className="sp-w-kicker"><StarSpark size={11}/>{w.place} · 观象与实时气象</span>
      {w.aqi && <span className={'sp-aqi a-' + w.aqi.slug} title={w.aqi.advice}>空气{w.aqi.level} · AQI {w.aqi.value}</span>}
    </div>

    <div className="sp-w-astrolabe-box">
      <div className="sp-w-astrolabe-meta">
        <strong>{w.now.temp}°</strong>
        <span>{w.now.text} · 体感 {w.now.feels}°</span>
        <small>{today ? `今日 ${Math.round(today.min)}° ~ ${Math.round(today.max)}° · ` : ''}湿度 {w.now.humidity}% · {w.now.wind_level} 级风</small>
      </div>
      <AstrolabeWeatherSketch w={w}/>
    </div>

    <div className="sp-w-dress">
      <CoatLineIcon/>
      <div>
        <div className="sp-w-level">穿衣与出行 · {w.dress.level}（{w.dress.wear}）</div>
        {w.dress.tips.length > 0 && <p>{w.dress.tips.join('；')}。</p>}
      </div>
    </div>

    <ol className="sp-w-days">{w.days.slice(1, 4).map(d => <li key={d.date}>
      <small>{dayLabel(d.date).split(' · ')[1] || d.date.slice(5)}</small>
      <MiniWeatherSketch icon={d.icon}/>
      <span>{Math.round(d.min)}° ~ {Math.round(d.max)}°</span>
      {d.rain_prob >= 30 && <em>降水 {d.rain_prob}%</em>}
    </li>)}</ol>
    {w.stale && <p className="sp-w-src">天气服务暂时连不上，显示的是上次结果</p>}
  </section>;
}

function Skeleton({rows}: {rows: number}) {
  return <div className="sp-skeleton">{Array.from({length: rows}, (_, i) => <span key={i} style={{width: `${90 - i * 12}%`}}/>)}</div>;
}
