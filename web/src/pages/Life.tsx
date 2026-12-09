import {useCallback, useEffect, useRef, useState} from 'react';
import {BatteryLow, CreditCard, ExternalLink, Eye, LoaderCircle, PencilLine, Plug, RefreshCw, Save, Trash2, Wifi, Zap} from 'lucide-react';
import {api, type EcardData, type NetProduct, type NetworkData, type Utilities} from '../api';
import type {Nav} from '../App';

const CAMPUSES = ['海淀', '丰台', '海南'];
const AUTO_MS = 15 * 60 * 1000;
const fmt = (iso: string) => iso ? new Date(iso).toLocaleString('zh-CN', {month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit'}) : '';
const yuan = (n: number | null | undefined) => n === null || n === undefined ? '–' : n.toFixed(2);

export default function Life({nav}: {nav: Nav}) {
  const [u, setU] = useState<Utilities>();
  const [demo, setDemo] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const timer = useRef<number | undefined>(undefined);

  const refresh = useCallback(async (force = false, kinds?: string[]) => {
    setBusy(true); setError('');
    try { setU(await api<Utilities>('/utilities/refresh', 'POST', {force, kinds})); }
    catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }, []);

  useEffect(() => {
    api<Utilities>('/utilities').then(r => {
      setU(r);
      // 打开页面时只刷新过期的数据；之后每 15 分钟一次（页面在后台时跳过）
      if (r.linked && r.status === 'ok' && (r.network.stale || r.ecard.stale || (r.power.auto && r.power.dorm.room && r.power.stale))) refresh(false);
    }).catch(e => setError(e.message));
    timer.current = window.setInterval(() => { if (document.visibilityState === 'visible') refresh(false); }, AUTO_MS);
    return () => window.clearInterval(timer.current);
  }, [refresh]);

  async function showDemo(variant: string) {
    if (demo === variant) { setDemo(''); setU(await api<Utilities>('/utilities')); return; }
    setDemo(variant); setU(await api<Utilities>('/utilities/demo?variant=' + variant));
  }

  const view = u;
  const updated = view && [view.network.data?.updated, view.power.data?.updated, view.ecard.data?.updated].filter(Boolean).sort().pop();
  return <div className="sp-page sp-life">
    <header className="sp-page-head"><div><h1>生活舱</h1>
      <p>网费 · 电费 · 校园卡：校园网流量、宿舍剩余电量、校园卡余额，用你的统一身份认证从学校各系统读取。{updated && !view?.demo ? `最近更新 ${fmt(updated)}。` : ''}</p></div>
      <div className="sp-actions">
        {view?.linked && !view.demo && <button className="sp-btn" onClick={() => refresh(true)} disabled={busy}>
          {busy ? <LoaderCircle size={16} className="sp-spin"/> : <RefreshCw size={16}/>}立即刷新</button>}
        {view && (!view.linked || demo) && <>
          <button className={'sp-btn' + (demo === 'default' ? ' primary' : '')} onClick={() => showDemo('default')}><Eye size={16}/>示例：只有免费额度</button>
          <button className={'sp-btn' + (demo === 'packages' ? ' primary' : '')} onClick={() => showDemo('packages')}><Eye size={16}/>示例：买了流量包</button></>}
      </div></header>
    {error && <div className="sp-alert" role="alert">{error}</div>}
    {view?.demo && <div className="sp-alert warn">正在看示例数据（数值虚构），再点一次按钮回到你自己的数据。</div>}
    {view && !view.linked && !view.demo && <div className="sp-empty-block sp-panel">
      <p>这些数据要用你的统一身份认证读取。先在“我的”页面用学号登录校园账号；没绑定时也可以手动记电量读数。</p>
      <button className="sp-btn primary" onClick={() => nav('/me')}>去绑定校园账号</button></div>}
    {view?.status === 'expired' && <div className="sp-alert warn">校园账号登录已过期，下面是上次查到的数据。去“我的”页面重新登录一次即可。</div>}
    {view && <LifeStats u={view}/>}
    {!view ? <LoaderCircle className="sp-spin"/> : <div className="sp-life-grid">
      <NetworkCard slot={view.network} url={view.urls.network} busy={busy}/>
      <PowerCard u={view} busy={busy} onChange={setU} onRefresh={() => refresh(true, ['power'])}/>
      <EcardCard slot={view.ecard} busy={busy}/>
    </div>}
  </div>;
}

/** 页面顶部的四个大数字：只读取下面三张卡片已经在用的数据，不额外请求接口 */
function LifeStats({u}: {u: Utilities}) {
  const net = u.network.data;
  const p = net?.products[0];
  const kwh = u.power.data?.kwh ?? u.power.last?.kwh;
  const level = u.power.data?.level ?? (kwh === undefined ? '' : kwh < 20 ? 'critical' : kwh < 50 ? 'warning' : 'healthy');
  const est = u.power.estimate;
  const card = u.ecard.data;
  if (!net && kwh === undefined && !card) return null;
  return <div className="sp-life-stats">
    {net && <div className="sp-stat-tile tone-inverse"><small>校园网余额</small><strong>{yuan(net.balance)}<em>元</em></strong><span>状态 {net.status || '未知'}{net.arrears ? ` · ${net.arrears === '否' ? '未欠费' : '欠费'}` : ''}</span></div>}
    {kwh !== undefined && <div className={'sp-stat-tile ' + (level === 'critical' || u.power.low ? 'tone-danger' : 'tone-accent')}><small>宿舍剩余电量</small><strong>{kwh}<em>度</em></strong><span>{est && est.days_left !== null ? `约还能用 ${est.days_left} 天` : '多查几天就能估算还能用几天'}</span></div>}
    {card && <div className="sp-stat-tile tone-info"><small>校园卡余额</small><strong>{yuan(card.balance)}<em>元</em></strong><span>本月消费 {yuan(card.month.expense)} 元</span></div>}
    {p && p.mode !== 'unlimited' && p.free_gb !== null && <div className="sp-stat-tile"><small>免费额度剩余</small><strong>{p.free_left_gb ?? '–'}<em>GB</em></strong><span>共 {p.free_gb} GB{p.checkout_date ? ` · ${p.checkout_date} 结算` : ''}</span></div>}
  </div>;
}

function Ring({pct, color, children}: {pct: number; color: string; children: React.ReactNode}) {
  const r = 52, c = 2 * Math.PI * r;
  return <div className="sp-qring"><svg viewBox="0 0 120 120" aria-hidden="true">
    <circle cx="60" cy="60" r={r} className="track"/>
    <circle cx="60" cy="60" r={r} className="bar" style={{stroke: color, strokeDasharray: `${c * pct / 100} ${c}`}}/></svg>
    <div>{children}</div></div>;
}

const tone = (pct: number | null) => pct === null ? 'var(--sp-primary)' : pct > 35 ? 'var(--sp-green)' : pct > 15 ? 'var(--sp-amber)' : 'var(--sp-red)';

function NetworkCard({slot, url, busy}: {slot: Utilities['network']; url: string; busy: boolean}) {
  const d: NetworkData | null = slot.data;
  const p: NetProduct | undefined = d?.products[0];
  return <section className="sp-panel sp-net">
    <header><h2><Wifi size={18}/>校园网</h2>{busy && !d && <LoaderCircle size={16} className="sp-spin"/>}</header>
    {slot.error && <div className="sp-alert warn">{slot.error}</div>}
    {!d ? <p className="sp-empty-line">{busy ? '正在查询…' : '还没有数据。'}</p> : <>
      <div className="sp-net-top">
        <div><small>账户余额</small><strong>{yuan(d.balance)}<em>元</em></strong></div>
        <div><small>账号状态</small><b className={d.status === '正常' ? 'ok' : 'warn'}>{d.status || '未知'}</b></div>
        <div><small>是否欠费</small><b className={d.arrears === '否' ? 'ok' : 'warn'}>{d.arrears || '未知'}</b></div>
      </div>
      {p && <>
        {p.mode === 'unlimited' ? <p className="sp-muted">计费策略不限流量：{p.billing}</p> : p.free_gb !== null && <div className="sp-net-free">
          <Ring pct={p.free_left_pct ?? 0} color={tone(p.free_left_pct)}>
            <strong>{p.free_left_gb ?? '–'}</strong><small>GB 剩余</small></Ring>
          <div>
            <h3>免费额度 {p.free_gb} GB</h3>
            <p>本期已用 <b>{p.used}</b>{p.over_gb > 0 && <>，已超出 <b className="warn">{p.over_gb} GB</b></>}</p>
            <p className="sp-muted small">{p.overage && `超出后：${p.overage}`}{p.scope && ` · ${p.scope}`}</p>
            <p className="sp-muted small">在线 {p.online} · 登录 {p.logins} 次 · {p.checkout_date} 结算</p>
          </div>
        </div>}
        {p.mode === 'with_packages' ? <div className="sp-pkgs"><h3>已购流量包</h3>{p.packages.map(k => <div className="sp-quota" key={k.name + k.bought}>
          <div className="sp-quota-head"><span><b>{k.name}</b>{k.bought && ` · ${k.bought} 购买`}</span><span>剩余 <b>{k.remain}</b> / {k.total}</span></div>
          {k.remain_pct !== null && <div className="sp-bar" role="progressbar" aria-valuenow={k.remain_pct} aria-valuemin={0} aria-valuemax={100}>
            <span style={{width: k.remain_pct + '%', background: tone(k.remain_pct)}}/></div>}
        </div>)}<p className="sp-muted small">流量包和免费额度分开显示：学校的统计口径里两者的用量可能重叠，不能直接相加。</p></div>
          : p.mode === 'default_free' && <p className="sp-muted small">没有购买其他流量包，按默认免费额度计费。</p>}
        <dl className="sp-kv"><div><dt>产品</dt><dd>{p.name}</dd></div>{d.identity && <div><dt>身份</dt><dd>{d.identity}</dd></div>}
          <div><dt>本期消费</dt><dd>{p.charge}</dd></div><div><dt>产品余额</dt><dd>{p.balance}</dd></div></dl>
      </>}
      <p className="sp-muted small">{fmt(d.updated)} 更新 · <a href={url} target="_blank" rel="noreferrer">校园网自助服务 <ExternalLink size={12}/></a></p>
    </>}
  </section>;
}

const TICKS = [0, 20, 50, 100, 200];
const scale = (kwh: number) => { // 分段刻度：0–20、20–50、50–100、100–200 各占四分之一，200 以上顶格
  for (let i = 1; i < TICKS.length; i++) if (kwh <= TICKS[i]) return ((i - 1) + (kwh - TICKS[i - 1]) / (TICKS[i] - TICKS[i - 1])) * 25;
  return 100;
};

function PowerCard({u, busy, onChange, onRefresh}: {u: Utilities; busy: boolean; onChange: (u: Utilities) => void; onRefresh: () => void}) {
  const power = u.power;
  const [dorm, setDorm] = useState(power.dorm);
  const [kwh, setKwh] = useState('');
  const [msg, setMsg] = useState('');
  useEffect(() => setDorm(power.dorm), [power.dorm.room, power.dorm.campus, power.dorm.threshold]);
  const live = power.data;
  const est = power.estimate;
  async function saveDorm(next = dorm) {
    setMsg('');
    try {
      const r = await api<Utilities>('/utilities/dorm', 'PUT', next); onChange(r);
      if (r.linked && r.power.auto && r.power.dorm.room) onChange(await api<Utilities>('/utilities/refresh', 'POST', {kinds: ['power']}));
    } catch (err) { setMsg((err as Error).message); }
  }
  async function record(e: React.FormEvent) {
    e.preventDefault(); setMsg('');
    try { onChange(await api<Utilities>('/utilities/power', 'POST', {kwh: Number(kwh)})); setKwh(''); window.dispatchEvent(new Event('studypod:alerts')); }
    catch (err) { setMsg((err as Error).message); }
  }
  async function remove(id: string) { onChange(await api<Utilities>('/utilities/power/' + id, 'DELETE')); }
  const shown = live?.kwh ?? power.last?.kwh;
  const level = live?.level ?? (shown === undefined ? '' : shown < 20 ? 'critical' : shown < 50 ? 'warning' : 'healthy');
  return <section className="sp-panel sp-power">
    <header><h2><Zap size={18}/>宿舍电量</h2>
      <span className="sp-actions">
        {power.auto && power.dorm.room && !u.demo && <button className="sp-icon" onClick={onRefresh} disabled={busy} aria-label="刷新电量">
          {busy ? <LoaderCircle size={15} className="sp-spin"/> : <RefreshCw size={15}/>}</button>}
        <a className="sp-btn ghost" href={u.urls.power} target="_blank" rel="noreferrer"><Plug size={15}/>官方电费页面</a></span></header>
    {power.error && power.auto && <div className="sp-alert warn">{power.error}</div>}
    {shown === undefined ? <p className="sp-muted">{power.auto ? (power.dorm.room ? (busy ? '正在查询…' : '还没有查到，点右上角刷新。') : '先在下面设置宿舍号，平台会自动查询剩余电量。')
      : '缴费平台目前只有丰台校区的电费项目，其他校区请在官方页面查到后，在下面记一笔。'}</p> : <>
      <div className={'sp-kwh l-' + level}>
        <strong>{shown}<em>度</em></strong>
        <span>{live ? `${live.room_name || live.room} · ${fmt(live.updated)} 查询` : `手动记录 · ${fmt(power.last!.at)}`}</span>
      </div>
      <div className="sp-scale" aria-label={`剩余 ${shown} 度`}>
        <div className="sp-scale-bar"><span className={'l-' + level} style={{width: scale(shown) + '%'}}/></div>
        <div className="sp-scale-ticks">{TICKS.map((t, i) => <i key={t} style={{left: i * 25 + '%'}}>{t === 200 ? '200+' : t}</i>)}</div>
      </div>
      <div className="sp-power-now">
        <div><small>日均用电</small><strong>{est ? est.daily : '–'}<em>度</em></strong><span>{est ? `${est.based_on[0]} ~ ${est.based_on[1]}` : '多查几天就能估算'}</span></div>
        <div><small>还能用</small><strong>{est && est.days_left !== null ? est.days_left : '–'}<em>天</em></strong><span>按最近用量</span></div>
        <div><small>提醒线</small><strong>{power.dorm.threshold}<em>度</em></strong><span>低于时站内提醒</span></div>
      </div>
    </>}
    {power.low && <div className="sp-alert warn"><BatteryLow size={16}/>电量已低于提醒线，记得到官方页面充值。</div>}
    {live && live.favorites.length > 1 && <div className="sp-chips tight"><small className="sp-muted">缴费平台里的常用宿舍：</small>
      {live.favorites.map(r => <button key={r} className={r === power.dorm.room ? 'on' : ''} onClick={() => saveDorm({...dorm, room: r})}>{r}</button>)}</div>}
    <details className="sp-dorm" open={!power.dorm.room}>
      <summary>宿舍：{power.dorm.room ? `${power.dorm.campus ? power.dorm.campus + '校区 ' : ''}${power.dorm.room}` : '未设置'} · 提醒线 {power.dorm.threshold} 度</summary>
      <form onSubmit={e => { e.preventDefault(); saveDorm(); }} className="sp-row3">
        <label className="sp-field">校区<select value={dorm.campus} onChange={e => setDorm({...dorm, campus: e.target.value})}>
          <option value="">请选择</option>{CAMPUSES.map(c => <option key={c} value={c}>{c}</option>)}</select></label>
        <label className="sp-field">宿舍号<input value={dorm.room} onChange={e => setDorm({...dorm, room: e.target.value})} placeholder="楼-层-房间，如 1-2-1203" maxLength={24}/></label>
        <label className="sp-field">提醒线（度）<input type="number" min={0} max={500} value={dorm.threshold} onChange={e => setDorm({...dorm, threshold: Number(e.target.value)})}/></label>
        <button className="sp-btn" disabled={u.demo}><Save size={15}/>保存宿舍</button>
      </form>
    </details>
    <details className="sp-dorm" open={!power.auto && !!power.dorm.room}>
      <summary><PencilLine size={13}/> 手动记一笔（自动查询不可用时）</summary>
      {!power.auto && <ol className="sp-steps">{power.steps.map(s => <li key={s}>{s}</li>)}</ol>}
      <form className="sp-inline-form" onSubmit={record}>
        <input type="number" min={0} max={10000} step="0.1" required value={kwh} onChange={e => setKwh(e.target.value)} placeholder="剩余电量（度）" aria-label="剩余电量"/>
        <button className="sp-btn primary" disabled={u.demo}><Save size={15}/>记一笔</button>
      </form>
    </details>
    {power.readings.length > 0 && <details className="sp-dorm"><summary>读数历史 · {power.readings.length} 条</summary>
      <ul className="sp-readings">{power.readings.map(r => <li key={r.id}>
        <span>{fmt(r.at)} · {r.source === 'auto' ? '自动' : '手动'}</span><b>{r.kwh} 度</b>
        {!u.demo && <button className="sp-icon" onClick={() => remove(r.id)} aria-label="删除这条读数"><Trash2 size={14}/></button>}</li>)}</ul></details>}
    {msg && <p className="sp-muted small">{msg}</p>}
  </section>;
}

function EcardCard({slot, busy}: {slot: Utilities['ecard']; busy: boolean}) {
  const d: EcardData | null = slot.data;
  return <section className="sp-panel sp-ecard">
    <header><h2><CreditCard size={18}/>校园卡</h2>{busy && !d && <LoaderCircle size={16} className="sp-spin"/>}</header>
    {slot.error && <div className="sp-alert warn">{slot.error}</div>}
    {!d ? <p className="sp-empty-line">{busy ? '正在查询…' : '还没有数据。'}</p> : <>
      <div className="sp-card-face">
        <div className="sp-card-head"><span>校园一卡通 · MUC CAMPUS CARD</span><CreditCard size={18}/></div>
        <small>当前可用余额</small>
        <strong>{yuan(d.balance)}<em>元</em></strong>
      </div>
      <div className="sp-power-now">
        <div><small>本月消费</small><strong>{yuan(d.month.expense)}<em>元</em></strong><span>{d.month.from.slice(5)} 起</span></div>
        <div><small>本月入账</small><strong>{yuan(d.month.income)}<em>元</em></strong><span>充值、补助等</span></div>
        <div><small>交易笔数</small><strong>{d.month.count}<em>笔</em></strong><span>本月</span></div>
      </div>
      {d.month.recent.length > 0 ? <ul className="sp-trades">{d.month.recent.map((t, i) => <li key={t.time + i}>
        <div><b>{t.merchant || t.summary}</b><small>{t.time.slice(5, 16)}{t.merchant && t.summary && t.summary !== t.merchant ? ` · ${t.summary}` : ''}</small></div>
        <span className={t.amount < 0 ? 'out' : 'in'}>{t.amount > 0 ? '+' : ''}{t.amount.toFixed(2)}</span></li>)}</ul>
        : <p className="sp-empty-line">本月还没有交易。</p>}
      <p className="sp-muted small">{fmt(d.updated)} 更新 · 明细只有你自己能看到</p>
    </>}
  </section>;
}
