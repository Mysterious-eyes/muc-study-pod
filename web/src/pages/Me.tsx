import {useEffect, useState} from 'react';
import {BellRing, CheckCircle2, ChevronRight, CircleAlert, FileUp, GraduationCap, Library, LogOut, Save, Send, ShieldCheck, Trash2, Unlink, UserRound} from 'lucide-react';
import {api, getToken, profileText, TOKEN_HEADER, type CampusAccount, type Platform, type Profile, type User} from '../api';
import ProfileFields from '../components/ProfileFields';
import CampusLogin from '../components/CampusLogin';

type Rule = {tags: string[]; keywords: string[]; min_score: number; email: string; wecom: string; enabled: boolean};
type KDoc = {id: string; title: string; chunks: number; created: string};
const TAGS = ['考试成绩', '选课学籍', '奖助评优', '竞赛创新', '讲座活动', '就业实习', '升学深造', '学位论文', '交流留学', '生活服务', '安全健康', '志愿实践'];
type SourceRow = {id: string; name: string; url: string; restricted?: boolean; run?: {status: string; found: number; added: number; finished: string; message: string}};

export default function Me({user, platform, onChange, onLogout, onAdmin}: {user: User; platform?: Platform; onChange: () => Promise<void>; onLogout: () => void; onAdmin?: () => void}) {
  const [profile, setProfile] = useState<Profile>(user.profile);
  const [saved, setSaved] = useState(false);
  const [sources, setSources] = useState<SourceRow[]>([]);
  useEffect(() => { api('/notices/meta').then(m => setSources(m.sources)).catch(() => {}); }, []);
  async function save() {
    await api('/auth/profile', 'PUT', profile);
    await onChange(); setSaved(true); setTimeout(() => setSaved(false), 2500);
  }
  return <div className="sp-page sp-me-page">
    <section className="sp-panel sp-me-banner">
      <span className="sp-avatar sp-avatar-lg">{user.display.slice(0, 1)}</span>
      <div className="sp-me-info">
        <div className="sp-me-title">
          <h1>{user.display}</h1>
          {user.admin && <span className="sp-admin-badge small"><ShieldCheck size={12}/>管理员</span>}
          {user.campus && <span className={'sp-pill ' + (user.campus === 'ok' ? 'ok' : 'warn')}>{user.campus === 'ok' ? '校园账号已连接' : '登录已过期'}</span>}
        </div>
        <p>{profileText(user.profile) || '尚未完善个人画像'} · 画像仅保存在本平台用于通知个性化排序</p>
      </div>
      <button className="sp-btn" onClick={onLogout}><LogOut size={16}/>退出登录</button>
    </section>

    {user.admin && onAdmin && <button className="sp-admin-entry" onClick={onAdmin}>
      <ShieldCheck size={22}/>
      <span><b>管理后台</b><small>平台大模型接口 · 论文模块数据存储 · 问答知识库</small></span>
      <ChevronRight size={18}/>
    </button>}

    <div className="sp-me-layout">
      <div className="sp-me-main">
        <Campus user={user} onChange={onChange}/>
        <section className="sp-panel sp-section">
          <header><h2><UserRound size={18}/>身份与偏好</h2></header>
          <ProfileFields value={profile} onChange={setProfile}/>
          <button className="sp-btn primary" onClick={save}>{saved ? <><CheckCircle2 size={16}/>已保存</> : <><Save size={16}/>保存</>}</button>
          <details className="sp-howto">
            <summary>通知是怎么筛选的？</summary>
            <ol>
              <li><b>来源先验</b>：教务处、研究生院、就业网加分；学校主站“通知公告”以采购和人事为主，减分。</li>
              <li><b>关键词信号</b>：标题里的“学生、选课、奖学金、竞赛、实习……”加分，“比选、采购、职称、经费、教职工……”减分；标题权重是正文的两倍。</li>
              <li><b>称呼语</b>：正文开头写“全体教职工：”还是“各位同学：”，是最可靠的受众信号。</li>
              <li><b>个人画像</b>：研究生院通知对本科生减分；“2027届”“2023级”与你匹配时加分；其他校区的通知减分；发布超过 4 个月的降权。</li>
              <li><b>兴趣</b>：下面“兴趣”里填的词（如 民族学、考古）出现在标题里加 8 分。</li>
              <li><b>大模型复核</b>（配置大模型后启用）：规则分在 30–75 之间、规则拿不准的通知交给大模型再看一眼，它给出“对学生的价值” 0–100 分和一句理由；修正值 = (模型分 − 规则分) × 0.6，最多 ±25 分，作为单独一行写进明细。规则决定大局，模型只在拿不准的地方纠偏。</li>
              <li>相关度 ≥ 55 且不是教职工通知，就进入“为你筛选”。每条通知都能看到具体加减分；觉得不对就点“有用 / 与我无关”。感兴趣的通知点日历按钮，把截止或活动时间加入日程。</li>
            </ol>
          </details>
        </section>
        {platform?.modules.some(m => m.id === 'alerts') && <Alerts/>}
        {!user.admin && platform?.modules.some(m => m.id === 'knowledge') && <Knowledge admin={false}/>}
      </div>

      <aside className="sp-panel sp-me-aside">
        <header><h2>平台状态</h2></header>
        <ul className="sp-status">
          <li>{platform?.llm.available ? <CheckCircle2 size={16} className="ok"/> : <CircleAlert size={16} className="warn"/>}
            <span><b>大模型</b>{platform?.llm.available ? `已接入 ${platform.llm.model}` : user.admin ? '未配置，智能体使用离线规则模式。在“管理后台”里填写接口即可' : '未配置，智能体使用离线规则模式；通知 AI 要点不可用'}</span></li>
          {platform?.modules.map(m => <li key={m.id} title={m.description}><CheckCircle2 size={16} className="ok"/><span><b>{m.name}</b><span className="sp-clamp">{m.description}</span></span></li>)}
        </ul>
        <h3 className="sp-sub">通知来源</h3>
        <ul className="sp-status small sp-sources">{sources.map(s => <li key={s.id} title={s.run?.message || ''}>
          {s.run?.status === 'ok' ? <CheckCircle2 size={14} className="ok"/> : <CircleAlert size={14} className="warn"/>}
          <span><a href={s.url} target="_blank" rel="noreferrer"><b>{s.name}</b></a>{s.run ? (s.run.status === 'ok' ? `解析 ${s.run.found} 条` : s.run.message || s.run.status) : s.restricted ? '有同学绑定校园账号后读取' : '尚未抓取'}</span>
        </li>)}</ul>
        <p className="sp-muted small">{platform?.notice}</p>
      </aside>
    </div>
  </div>;
}

function Campus({user, onChange}: {user: User; onChange: () => Promise<void>}) {
  const [acct, setAcct] = useState<CampusAccount | null>();
  const [relogin, setRelogin] = useState(false);
  const load = () => api<{account: CampusAccount | null}>('/auth/campus/status').then(r => setAcct(r.account)).catch(() => setAcct(null));
  useEffect(() => { load(); }, []);
  async function unlink() {
    if (!confirm('解除后会删除平台保存的学校登录状态，门户通知、网费、课表将不再更新。确定吗？')) return;
    await api('/auth/campus', 'DELETE'); await load(); await onChange();
  }
  if (acct === undefined) return null;
  const done = async () => { setRelogin(false); await load(); await onChange(); };
  return <section className="sp-panel sp-section sp-campus" id="campus">
    <header><h2><GraduationCap size={18}/>校园账号</h2>
      {acct && <span className={'sp-pill ' + (acct.status === 'ok' ? 'ok' : 'warn')}>{acct.status === 'ok' ? '已连接' : '登录已过期'}</span>}</header>
    {acct && !relogin ? <div className="sp-campus-row">
      <dl className="sp-kv">
        <div><dt>学号</dt><dd>{acct.student_id}</dd></div>
        <div><dt>姓名</dt><dd>{acct.real_name || '—'}</dd></div>
        <div><dt>学院</dt><dd>{acct.college || '—'}</dd></div>
        <div><dt>最近一次访问学校系统</dt><dd>{acct.checked ? new Date(acct.checked).toLocaleString('zh-CN') : '—'}</dd></div>
      </dl>
      <p className="sp-muted small">{acct.status === 'ok' ? '平台用这个登录状态读取信息门户通知、研究生课表、网费、宿舍电量和校园卡。学校的登录状态过期后需要你重新登录一次（平台不保存密码，无法自动续期）。'
        : '学校的登录状态已过期，门户通知、课表、网费电费和校园卡暂停更新。重新登录一次即可恢复。'}</p>
      <div className="sp-actions"><button className="sp-btn primary" onClick={() => setRelogin(true)}><GraduationCap size={16}/>{acct.status === 'ok' ? '重新登录' : '重新登录恢复'}</button>
        <button className="sp-btn" onClick={unlink}><Unlink size={15}/>解除绑定</button></div>
    </div> : <div className="sp-campus-bind">
      <div className="sp-campus-intro">
        <p className="sp-muted">{acct ? '输入统一认证密码，刷新学校登录状态。' : '用学号绑定统一身份认证后，平台可以读取只有登录才能看到的信息：'}</p>
        {!acct && <ul className="sp-campus-gets">
          <li>信息门户通知栏</li><li>研究生课表，并自动补全入学年级和专业</li><li>校园网流量</li><li>丰台宿舍剩余电量</li><li>校园卡余额</li>
        </ul>}
      </div>
      <div>
        <CampusLogin onDone={done} submitLabel={acct ? '重新登录' : '绑定校园账号'} defaultId={acct?.student_id || (/^\d{6,}$/.test(user.name) ? user.name : '')}/>
        {relogin && <button className="sp-link" onClick={() => setRelogin(false)}>取消</button>}
      </div>
    </div>}
  </section>;
}

function Alerts() {
  const [rule, setRule] = useState<Rule>();
  const [emailOk, setEmailOk] = useState(false);
  const [kw, setKw] = useState('');
  const [msg, setMsg] = useState('');
  useEffect(() => { api('/alerts/rules').then(r => { setRule(r.rule); setKw(r.rule.keywords.join('，')); setEmailOk(r.email_available); }).catch(() => {}); }, []);
  if (!rule) return null;
  const toggle = (t: string) => setRule({...rule, tags: rule.tags.includes(t) ? rule.tags.filter(x => x !== t) : [...rule.tags, t]});
  async function save() {
    try {
      const r = await api('/alerts/rules', 'PUT', {...rule, keywords: kw.split(/[,，\s]+/).filter(Boolean)});
      setRule(r.rule); setMsg('已保存');
    } catch (e) { setMsg((e as Error).message); }
  }
  async function test() {
    const r = await api<Record<string, string>>('/alerts/test', 'POST');
    window.dispatchEvent(new Event('studypod:alerts'));
    setMsg('测试结果：' + Object.entries(r).map(([k, v]) => `${({inapp: '站内', email: '邮件', wecom: '企业微信'} as Record<string, string>)[k] || k} ${v === 'ok' ? '✓' : v}`).join('，'));
  }
  return <section className="sp-panel sp-section" id="alerts">
    <header><h2><BellRing size={18}/>订阅与推送</h2>
      <label className="sp-switch"><input type="checkbox" checked={rule.enabled} onChange={e => setRule({...rule, enabled: e.target.checked})}/><span/>{rule.enabled ? '已开启' : '已关闭'}</label></header>
    <p className="sp-muted small">每次抓到新通知，按下面的规则匹配，命中的汇总成一条提醒（不会刷屏）。教职工通知不会推送。</p>
    <div className="sp-field">关心的分类（不选 = 不限分类，只看相关度）
      <div className="sp-chips tight">{TAGS.map(t => <button type="button" key={t} className={rule.tags.includes(t) ? 'on' : ''} onClick={() => toggle(t)}>{t}</button>)}</div></div>
    <div className="sp-row2">
      <label className="sp-field">关键词（命中就推送，逗号分隔）<input value={kw} onChange={e => setKw(e.target.value)} placeholder="如：保研，挑战杯，四六级"/></label>
      <label className="sp-field">最低相关度：{rule.min_score}<input type="range" min={0} max={100} step={5} value={rule.min_score} onChange={e => setRule({...rule, min_score: Number(e.target.value)})}/></label>
    </div>
    <div className="sp-row2">
      <label className="sp-field">邮件提醒（可选）<input type="email" value={rule.email} onChange={e => setRule({...rule, email: e.target.value})} placeholder={emailOk ? '你的邮箱' : '管理员尚未配置邮件服务'} disabled={!emailOk && !rule.email}/></label>
      <label className="sp-field">企业微信群机器人（可选）<input value={rule.wecom} onChange={e => setRule({...rule, wecom: e.target.value})} placeholder="https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=…"/></label>
    </div>
    <div className="sp-actions"><button className="sp-btn primary" onClick={save}><Save size={16}/>保存订阅</button><button className="sp-btn" onClick={test}><Send size={15}/>发送测试</button>{msg && <span className="sp-muted small">{msg}</span>}</div>
  </section>;
}

export function Knowledge({admin}: {admin: boolean}) {
  const [data, setData] = useState<{docs: KDoc[]; stats: {notices: number; portal?: number; uploads: number; chunks: number}}>();
  const [msg, setMsg] = useState('');
  const [busy, setBusy] = useState(false);
  const load = () => api('/knowledge/docs').then(setData).catch(() => {});
  useEffect(() => { load(); }, []);
  async function upload(file: File) {
    setBusy(true); setMsg('');
    const form = new FormData(); form.append('file', file);
    try {
      const res = await fetch('/api/knowledge/docs', {method: 'POST', body: form, credentials: 'same-origin', headers: {[TOKEN_HEADER]: getToken()}});
      const body = await res.json();
      if (!res.ok) throw new Error(body.detail || '上传失败');
      setMsg(`已加入知识库：${body.title}`); load();
    } catch (e) { setMsg((e as Error).message); } finally { setBusy(false); }
  }
  async function remove(id: string) { await api('/knowledge/docs/' + id, 'DELETE'); load(); }
  return <section className="sp-panel sp-section">
    <header><h2><Library size={18}/>问答知识库</h2></header>
    <p className="sp-muted small">智能体回答“条件、流程、材料、时间”类问题时，从这里检索原文段落并注明出处。抓到的学生相关通知会自动加入（信息门户的通知只给绑定了校园账号的同学检索）；学生手册、学籍管理办法等文档由管理员上传。</p>
    {data && <div className="sp-kb-stats"><span><b>{data.stats.notices}</b>篇通知{data.stats.portal ? `（含门户 ${data.stats.portal} 篇，仅绑定校园账号可检索）` : ''}</span><span><b>{data.stats.uploads}</b>份文档</span><span><b>{data.stats.chunks}</b>个段落</span></div>}
    {data && data.docs.length > 0 && <ul className="sp-status small">{data.docs.map(d => <li key={d.id}><CheckCircle2 size={14} className="ok"/>
      <span><b>{d.title}</b>{d.chunks} 段 · {new Date(d.created).toLocaleDateString('zh-CN')}</span>
      {admin && <button className="sp-icon" onClick={() => remove(d.id)} aria-label="删除"><Trash2 size={14}/></button>}</li>)}</ul>}
    {admin ? <label className="sp-btn sp-upload"><FileUp size={16}/>{busy ? '上传中…' : '上传文档（txt / md / pdf / docx，≤10MB）'}
      <input type="file" accept=".txt,.md,.pdf,.docx" hidden disabled={busy} onChange={e => { const f = e.target.files?.[0]; if (f) upload(f); e.target.value = ''; }}/></label>
      : <p className="sp-muted small">只有管理员可以上传文档。</p>}
    {msg && <p className="sp-muted small">{msg}</p>}
  </section>;
}
