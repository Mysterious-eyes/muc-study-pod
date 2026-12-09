import {useEffect, useRef, useState} from 'react';
import {Bell as BellIcon, CheckCheck, Settings2} from 'lucide-react';
import {api} from '../api';
import type {Nav} from '../App';

type Item = {id: string; title: string; body: string; url: string; created: string; read: number};

/** 站内通知铃铛：订阅推送模块写入的提醒。每分钟刷新一次未读数。 */
export default function Bell({nav, light = false}: {nav: Nav; light?: boolean}) {
  const [open, setOpen] = useState(false);
  const [data, setData] = useState<{items: Item[]; unread: number}>({items: [], unread: 0});
  const box = useRef<HTMLDivElement>(null);
  const load = () => api('/alerts/notifications').then(setData).catch(() => {});
  useEffect(() => {
    load(); const t = setInterval(load, 60000);
    window.addEventListener('studypod:alerts', load);  // 发送测试、保存订阅后立即刷新
    return () => { clearInterval(t); window.removeEventListener('studypod:alerts', load); };
  }, []);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener('mousedown', close);
    return () => document.removeEventListener('mousedown', close);
  }, [open]);
  async function readAll() { await api('/alerts/notifications/read', 'POST', {}); load(); }
  const when = (iso: string) => new Date(iso).toLocaleString('zh-CN', {month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit'});

  return <div className={'sp-bell' + (light ? ' light' : '')} ref={box}>
    <button className="sp-bell-btn" onClick={() => { setOpen(!open); if (!open) load(); }} aria-label={`通知提醒${data.unread ? `，${data.unread} 条未读` : ''}`}>
      <BellIcon size={19}/>{data.unread > 0 && <em>{data.unread > 99 ? '99+' : data.unread}</em>}
    </button>
    {open && <div className="sp-bell-panel" role="dialog" aria-label="通知提醒">
      <header><strong>提醒</strong>
        <span>{data.unread > 0 && <button className="sp-link" onClick={readAll}><CheckCheck size={14}/>全部已读</button>}
          <button className="sp-link" onClick={() => { setOpen(false); nav('/me'); setTimeout(() => document.getElementById('alerts')?.scrollIntoView({behavior: 'smooth'}), 80); }}><Settings2 size={14}/>订阅设置</button></span>
      </header>
      {data.items.length === 0 ? <p className="sp-bell-empty">还没有提醒。按你订阅的分类和关键词，抓到新通知时会出现在这里。</p> :
        <ul>{data.items.map(i => <li key={i.id} className={i.read ? '' : 'unread'}>
          <strong>{i.title}</strong><p>{i.body}</p>
          <span>{when(i.created)}{i.url && <> · <a href={i.url} target="_blank" rel="noreferrer">原文</a></>}</span>
        </li>)}</ul>}
      <footer><button className="sp-link" onClick={() => { setOpen(false); nav('/notices'); }}>去看全部通知</button></footer>
    </div>}
  </div>;
}
