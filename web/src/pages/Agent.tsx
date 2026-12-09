import {useEffect, useRef, useState} from 'react';
import ReactMarkdown from 'react-markdown';
import {ArrowUp, BookOpen, CalendarCheck, CalendarClock, ChevronDown, FileText, Megaphone, RotateCcw, Sparkles, Wrench} from 'lucide-react';
import {api, type AgentReply, type Card, type User} from '../api';
import type {Nav} from '../App';

type Msg = {role: 'user' | 'assistant'; content: string; reply?: AgentReply; error?: boolean};
const TOOL_NAMES: Record<string, string> = {
  search_notices: '检索校园通知', upcoming_deadlines: '查看截止日期', notice_detail: '阅读通知正文', official_links: '查找官网入口',
  search_my_papers: '检索我的论文库', reading_queue: '查看阅读队列', recent_paper_notes: '读取论文笔记', daily_brief: '生成今日简报',
  search_knowledge: '检索问答知识库', add_schedule_item: '加入日程', my_schedule: '查看日程', weather: '查询天气穿衣',
  utility_balance: '查询网费电费'};
const STORE = 'studypod:agent-chat';

function loadHistory(uid: string): Msg[] {
  try { return JSON.parse(sessionStorage.getItem(STORE + uid) || '[]'); } catch { return []; }
}

export default function Agent({user, nav}: {user: User; nav: Nav}) {
  const [msgs, setMsgs] = useState<Msg[]>(() => loadHistory(user.id));
  const [input, setInput] = useState('');
  const [busy, setBusy] = useState(false);
  const [suggest, setSuggest] = useState<string[]>([]);
  const [llm, setLlm] = useState<{available: boolean; model: string}>();
  const end = useRef<HTMLDivElement>(null);
  const started = useRef(false);

  useEffect(() => { api('/agent/suggestions').then(r => { setSuggest(r.items); setLlm(r.llm); }).catch(() => {}); }, []);
  useEffect(() => { try { sessionStorage.setItem(STORE + user.id, JSON.stringify(msgs.slice(-30))); } catch { /* 隐私模式 */ } end.current?.scrollIntoView({behavior: 'smooth', block: 'end'}); }, [msgs, user.id]);
  useEffect(() => {
    const q = new URLSearchParams(location.search).get('q');
    if (q && !started.current) { started.current = true; history.replaceState(null, '', '/agent'); send(q); }
  }, []);

  async function send(text: string) {
    const content = text.trim();
    if (!content || busy) return;
    const next: Msg[] = [...msgs, {role: 'user', content}];
    setMsgs(next); setInput(''); setBusy(true);
    try {
      const reply = await api<AgentReply>('/agent/chat', 'POST', {messages: next.filter(m => !m.error).map(({role, content}) => ({role, content}))});
      setMsgs(m => [...m, {role: 'assistant', content: reply.reply, reply}]);
    } catch (e) {
      setMsgs(m => [...m, {role: 'assistant', content: (e as Error).message, error: true}]);
    } finally { setBusy(false); }
  }

  return <div className="sp-page sp-agent">
    <header className="sp-agent-head">
      <div><h1><Sparkles size={22}/>校园智能体</h1>
        <p>问通知、查截止、找论文。回答基于学校官网通知和你自己的论文库，每一步都可以展开查看。</p></div>
      <div className="sp-actions">
        <span className={'sp-badge ' + (llm?.available ? 'blue' : 'gray')} title={llm?.available ? '已接入大模型，支持多轮工具调用' : '未配置模型：按关键词路由到工具，答案仍来自真实数据'}>{llm?.available ? `模型 · ${llm.model}` : '离线规则模式'}</span>
        {msgs.length > 0 && <button className="sp-btn ghost" onClick={() => setMsgs([])}><RotateCcw size={15}/>新对话</button>}
      </div>
    </header>

    <div className="sp-chat">
      {msgs.length === 0 && <div className="sp-chat-empty">
        <div className="sp-orb"><Sparkles size={28}/></div>
        <h2>你好，{user.display}，想了解什么？</h2>
        <div className="sp-suggest grid">{suggest.map(s => <button key={s} onClick={() => send(s)}>{s}</button>)}</div>
      </div>}
      {msgs.map((m, i) => m.role === 'user'
        ? <div key={i} className="sp-msg user"><div className="sp-bubble">{m.content}</div></div>
        : <div key={i} className={'sp-msg bot' + (m.error ? ' error' : '')}>
          <span className="sp-bot-avatar"><Sparkles size={16}/></span>
          <div className="sp-bubble">
            {m.reply?.notice && <p className="sp-muted small">{m.reply.notice}</p>}
            {m.reply && m.reply.steps.length > 0 && <Steps steps={m.reply.steps}/>}
            <div className="sp-md"><ReactMarkdown components={{a: ({href, children}) => <a href={href} target="_blank" rel="noreferrer">{children}</a>}}>{m.content}</ReactMarkdown></div>
            {m.reply && m.reply.cards.length > 0 && <div className="sp-cards">{m.reply.cards.map(c => <CardView key={c.type + c.id} c={c} nav={nav}/>)}</div>}
          </div>
        </div>)}
      {busy && <div className="sp-msg bot"><span className="sp-bot-avatar"><Sparkles size={16}/></span><div className="sp-bubble"><span className="sp-typing"><i/><i/><i/></span></div></div>}
      <div ref={end}/>
    </div>

    <form className="sp-composer" onSubmit={e => { e.preventDefault(); send(input); }}>
      <textarea value={input} rows={1} onChange={e => setInput(e.target.value)} placeholder="例如：四六级什么时候报名？我最近在读哪些论文？"
        onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(input); } }}/>
      <button className="sp-btn primary round" disabled={busy || !input.trim()} aria-label="发送"><ArrowUp size={18}/></button>
    </form>
  </div>;
}

function Steps({steps}: {steps: AgentReply['steps']}) {
  const [open, setOpen] = useState(false);
  return <div className={'sp-steps' + (open ? ' open' : '')}>
    <button onClick={() => setOpen(!open)}><Wrench size={13}/>调用了 {steps.length} 个工具：{steps.map(s => TOOL_NAMES[s.tool] || s.tool).join('、')}<ChevronDown size={14}/></button>
    {open && <ol>{steps.map((s, i) => <li key={i}><code>{s.tool}</code>{Object.keys(s.args).length ? <span>{JSON.stringify(s.args)}</span> : null}<b>→ {s.summary}</b></li>)}</ol>}
  </div>;
}

function CardView({c, nav}: {c: Card; nav: Nav}) {
  const Icon = c.type === 'paper' ? BookOpen : c.type === 'deadline' ? CalendarClock : c.type === 'doc' ? FileText : c.type === 'schedule' ? CalendarCheck : Megaphone;
  const body = <><Icon size={16}/><span><strong>{c.title}</strong><small>{c.meta}</small></span></>;
  if (c.type === 'paper') return <button className="sp-card" onClick={() => nav('/papers')}>{body}</button>;
  if (c.type === 'schedule' && !c.url) return <button className="sp-card" onClick={() => nav('/schedule')}>{body}</button>;
  return c.url ? <a className="sp-card" href={c.url} target="_blank" rel="noreferrer">{body}</a> : <div className="sp-card">{body}</div>;
}
