import {useEffect, useState} from 'react';
import {Archive, Cpu, Download, HardDrive, RefreshCw, RotateCcw, Save, ShieldCheck, Trash2, Zap} from 'lucide-react';
import {api, type Platform, type User} from '../api';
import {Knowledge} from './Me';

type LlmView = {base_url: string; model: string; has_key: boolean; key_hint: string; available: boolean;
  source: 'admin' | 'env' | 'none'; updated: string; env: {configured: boolean; model: string}};
type SpaceRow = {space: string; user_id: string; name: string; display: string; admin: boolean; has_data: boolean; bytes: number;
  pdfs?: number; papers?: number; saved?: number; notes?: number; directions?: number; boards?: number; updated?: string};
type Backup = {name: string; bytes: number; created: string};
type Storage = {users: SpaceRow[]; total_bytes: number; backups: Backup[]; disk_free: number};
type Msg = {ok: boolean; text: string} | undefined;

const size = (b: number) => b >= 2 ** 30 ? (b / 2 ** 30).toFixed(1) + ' GB' : b >= 2 ** 20 ? (b / 2 ** 20).toFixed(1) + ' MB'
  : b >= 1024 ? Math.round(b / 1024) + ' KB' : b + ' B';
const when = (iso?: string) => iso ? new Date(iso).toLocaleString('zh-CN', {year: 'numeric', month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit'}) : '—';
const SOURCE = {admin: '管理后台（本页保存的配置）', env: '服务器 .env 配置文件', none: '还没有配置'};

/** 管理后台：只有管理员能进。平台大模型接口、论文模块的数据存储、问答知识库。 */
export default function Admin({user, platform, onChange}: {user: User; platform?: Platform; onChange: () => Promise<void>}) {
  if (!user.admin) return <div className="sp-page"><div className="sp-alert">只有管理员可以打开管理后台。</div></div>;
  const has = (id: string) => !!platform?.modules.some(m => m.id === id);
  const jump = (id: string) => document.getElementById(id)?.scrollIntoView({behavior: 'smooth', block: 'start'});
  return <div className="sp-page sp-admin">
    <section className="sp-admin-hero">
      <span className="sp-admin-badge"><ShieldCheck size={14}/>管理员专用</span>
      <h1>管理后台</h1>
      <p>这里的设置作用于整个平台和所有同学。只有管理员能看到这一页。</p>
      <nav className="sp-admin-jump" aria-label="管理后台目录">
        <button onClick={() => jump('admin-llm')}><Cpu size={15}/>平台大模型</button>
        {has('papers') && <button onClick={() => jump('admin-papers')}><HardDrive size={15}/>论文数据存储</button>}
        {has('knowledge') && <button onClick={() => jump('admin-kb')}><Archive size={15}/>问答知识库</button>}
      </nav>
    </section>
    <LlmPanel onChange={onChange}/>
    {has('papers') && <PaperStorage/>}
    {has('knowledge') && <div id="admin-kb"><Knowledge admin/></div>}
  </div>;
}

function LlmPanel({onChange}: {onChange: () => Promise<void>}) {
  const [view, setView] = useState<LlmView>();
  const [form, setForm] = useState({base_url: '', model: '', api_key: ''});
  const [msg, setMsg] = useState<Msg>();
  const [busy, setBusy] = useState('');
  const show = (v: LlmView) => { setView(v); setForm({base_url: v.base_url, model: v.model, api_key: ''}); };
  useEffect(() => { api<LlmView>('/admin/llm').then(show).catch(e => setMsg({ok: false, text: e.message})); }, []);
  async function run(name: string, fn: () => Promise<void>) {
    setBusy(name); setMsg(undefined);
    try { await fn(); } catch (e) { setMsg({ok: false, text: (e as Error).message}); } finally { setBusy(''); }
  }
  const sameBase = !!view && form.base_url.trim().replace(/\/+$/, '') === view.base_url;
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) => setForm({...form, [k]: e.target.value});
  return <section className="sp-panel sp-section sp-admin-card" id="admin-llm">
    <header><h2><Cpu size={18}/>平台大模型接口</h2>
      {view && <span className={'sp-pill ' + (view.available ? 'ok' : 'warn')}>{view.available ? `已接入 ${view.model}` : '未配置'}</span>}</header>
    <p className="sp-muted small">整个平台共用这一套：校园智能体、通知的大模型复核和要点、论文模块的翻译和解读。
      同学在论文模块里单独配置了自己的模型时，论文模块用他自己的，清除后回到这里的平台模型。
      支持任何 OpenAI 兼容接口（DeepSeek、通义千问、Kimi、智谱……）。保存后立即生效，不用重启。</p>
    {view && <p className="sp-admin-source">当前配置来自：<b>{SOURCE[view.source]}</b>{view.updated ? ` · ${when(view.updated)} 保存` : ''}</p>}
    <div className="sp-admin-form">
      <label className="sp-field">接口地址<input value={form.base_url} onChange={set('base_url')} placeholder="https://api.deepseek.com/v1"/></label>
      <label className="sp-field">模型名称<input value={form.model} onChange={set('model')} placeholder="deepseek-chat"/></label>
      <label className="sp-field">API Key<input type="password" autoComplete="new-password" value={form.api_key} onChange={set('api_key')}
        placeholder={view?.has_key && sameBase ? `已保存（${view.key_hint}），留空保持不变` : '填写服务商开放平台的密钥'}/></label>
    </div>
    <div className="sp-actions">
      <button className="sp-btn primary" disabled={!!busy} onClick={() => run('save', async () => {
        const v = await api<LlmView>('/admin/llm', 'PUT', form); show(v); await onChange();
        setMsg({ok: true, text: `已保存，全平台立即改用 ${v.model}`});
      })}><Save size={16}/>{busy === 'save' ? '保存中…' : '保存并生效'}</button>
      <button className="sp-btn" disabled={!!busy || !form.base_url.trim() || !form.model.trim()} onClick={() => run('test', async () => {
        const r = await api<{model: string; reply: string}>('/admin/llm/test', 'POST', form);
        setMsg({ok: true, text: `连接成功：${r.model} 回复“${r.reply}”`});
      })}><Zap size={15}/>{busy === 'test' ? '测试中…' : '测试连接'}</button>
      {view?.source === 'admin' && <button className="sp-btn ghost" disabled={!!busy} onClick={() => {
        if (!confirm(view.env.configured ? `删除本页保存的配置，改回 .env 里的配置（${view.env.model}）？` : '删除本页保存的配置？服务器 .env 里没有配置，平台会暂时不接大模型。')) return;
        run('reset', async () => {
          const v = await api<LlmView>('/admin/llm', 'DELETE'); show(v); await onChange();
          setMsg({ok: true, text: v.available ? `已改回 .env 里的配置（${v.model}）` : '已删除，平台现在不接大模型'});
        });
      }}><RotateCcw size={15}/>恢复 .env 配置</button>}
    </div>
    {msg && <p className={'sp-admin-msg ' + (msg.ok ? 'ok' : 'err')} role="status">{msg.text}</p>}
    <p className="sp-muted small">“测试连接”只测表单里填的内容，不保存，会发起一次真实调用。密钥加密保存在服务器上，页面只显示末尾四位；换了接口地址需要重新填写密钥。</p>
  </section>;
}

function PaperStorage() {
  const [data, setData] = useState<Storage>();
  const [busy, setBusy] = useState('');
  const [msg, setMsg] = useState<Msg>();
  const load = () => api<Storage>('/papers/admin/storage').then(setData).catch(e => setMsg({ok: false, text: e.message}));
  useEffect(() => { load(); }, []);
  async function run(name: string, fn: () => Promise<void>) {
    setBusy(name); setMsg(undefined);
    try { await fn(); } catch (e) { setMsg({ok: false, text: (e as Error).message}); } finally { setBusy(''); }
  }
  const rows = data?.users ?? [];
  const used = rows.filter(u => u.has_data);
  const sum = (k: 'saved' | 'notes' | 'pdfs') => used.reduce((n, u) => n + (u[k] || 0), 0);
  const drop = (u: SpaceRow) => {
    if (!confirm(`清空「${u.display}」的论文数据？\n会删除 TA 的论文库、笔记、研究方向、专题导图和下载的 PDF，无法恢复。建议先导出或备份。`)) return;
    run('drop', async () => { await api('/papers/admin/storage/' + u.space, 'DELETE'); await load(); setMsg({ok: true, text: `已清空「${u.display}」的论文数据`}); });
  };
  return <section className="sp-panel sp-section sp-admin-card" id="admin-papers">
    <header><h2><HardDrive size={18}/>论文模块数据存储</h2>
      <button className="sp-btn ghost" onClick={() => run('load', load)} disabled={!!busy}><RefreshCw size={15}/>刷新</button></header>
    <p className="sp-muted small">每位同学的论文库、笔记、研究方向、专题导图和下载的 PDF 单独存放在服务器的 data/papernest/accounts/ 下。这里只统计数量和占用，不显示内容。</p>
    {data && <div className="sp-kb-stats">
      <span><b>{used.length}</b>位同学有数据</span><span><b>{size(data.total_bytes)}</b>总占用</span>
      <span><b>{sum('saved')}</b>篇收藏</span><span><b>{sum('notes')}</b>条笔记</span><span><b>{sum('pdfs')}</b>份 PDF</span>
    </div>}
    {data && <div className="sp-table-wrap"><table className="sp-table">
      <thead><tr><th>同学</th><th>收藏 / 论文</th><th>笔记</th><th>研究方向</th><th>导图</th><th>PDF</th><th>占用</th><th>最近更新</th><th><span className="sp-sr">操作</span></th></tr></thead>
      <tbody>{rows.map(u => <tr key={u.space} className={u.has_data ? '' : 'idle'}>
        <td className="who"><b>{u.display}</b>{u.admin && <em>管理员</em>}{u.name && u.name !== u.display && <small>{u.name}</small>}</td>
        {u.has_data ? <>
          <td>{u.saved ?? 0} / {u.papers ?? 0}</td><td>{u.notes ?? 0}</td><td>{u.directions ?? 0}</td><td>{u.boards ?? 0}</td>
          <td>{u.pdfs ?? 0}</td><td>{size(u.bytes)}</td><td>{when(u.updated)}</td>
          <td className="acts">
            <a className="sp-icon" href={`/api/papers/admin/storage/${u.space}/export`} download title="导出为压缩包" aria-label={`导出 ${u.display} 的论文数据`}><Download size={15}/></a>
            <button className="sp-icon danger" disabled={!!busy} onClick={() => drop(u)} title="清空" aria-label={`清空 ${u.display} 的论文数据`}><Trash2 size={15}/></button>
          </td>
        </> : <td colSpan={8} className="sp-muted">还没用过论文模块</td>}
      </tr>)}</tbody>
    </table></div>}
    <h3 className="sp-sub">服务器备份</h3>
    <p className="sp-muted small">把所有同学的论文数据打成一个压缩包，存在服务器的 data/backups/ 里，也可以下载到本机另存。{data ? `磁盘剩余 ${size(data.disk_free)}。` : ''}</p>
    <div className="sp-actions">
      <button className="sp-btn primary" disabled={!!busy} onClick={() => run('backup', async () => {
        const r = await api<{name: string; spaces: number; bytes: number}>('/papers/admin/backups', 'POST'); await load();
        setMsg({ok: true, text: `已备份 ${r.spaces} 位同学的数据（${size(r.bytes)}）：${r.name}`});
      })}><Archive size={16}/>{busy === 'backup' ? '正在备份，数据多时要一会儿…' : '立即备份全部'}</button>
    </div>
    {msg && <p className={'sp-admin-msg ' + (msg.ok ? 'ok' : 'err')} role="status">{msg.text}</p>}
    {data && data.backups.length > 0 && <ul className="sp-status small sp-backups">{data.backups.map(b => <li key={b.name}>
      <Archive size={14}/><span><b>{b.name}</b>{size(b.bytes)} · {when(b.created)}</span>
      <a className="sp-icon" href={`/api/papers/admin/backups/${b.name}`} download aria-label={`下载备份 ${b.name}`}><Download size={14}/></a>
      <button className="sp-icon danger" disabled={!!busy} aria-label={`删除备份 ${b.name}`} onClick={() => {
        if (confirm(`删除备份 ${b.name}？删除后无法恢复。`)) run('rm', async () => { const r = await api<{backups: Backup[]}>('/papers/admin/backups/' + b.name, 'DELETE'); setData(d => d && {...d, backups: r.backups}); });
      }}><Trash2 size={14}/></button>
    </li>)}</ul>}
  </section>;
}
