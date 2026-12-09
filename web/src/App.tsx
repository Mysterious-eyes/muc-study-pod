import {lazy, Suspense, useCallback, useEffect, useState} from 'react';
import {BookOpen, CalendarDays, House, LoaderCircle, Megaphone, ShieldCheck, Sparkles, UserRound, Zap} from 'lucide-react';
import {api, setToken, profileText, type Platform, type User} from './api';
import Login from './pages/Login';
import Home from './pages/Home';
import Notices from './pages/Notices';
import Agent from './pages/Agent';
import Me from './pages/Me';
import Schedule from './pages/Schedule';
import Life from './pages/Life';
import Bell from './components/Bell';
import Logo from './components/Logo';

// 论文模块体积较大（PDF.js），按需加载
const Papers = lazy(() => import('./pages/Papers'));
const Admin = lazy(() => import('./pages/Admin'));

export type Route = '/' | '/notices' | '/schedule' | '/life' | '/papers' | '/agent' | '/me' | '/admin';
const NAV: {path: Route; label: string; short: string; icon: typeof House; module?: string}[] = [
  {path: '/', label: '首页', short: '首页', icon: House},
  {path: '/notices', label: '校园通知', short: '通知', icon: Megaphone, module: 'notices'},
  {path: '/schedule', label: '日程中心', short: '日程', icon: CalendarDays, module: 'schedule'},
  {path: '/life', label: '生活舱', short: '生活', icon: Zap, module: 'utilities'},
  {path: '/papers', label: '论文研读', short: '论文', icon: BookOpen, module: 'papers'},
  {path: '/agent', label: '校园智能体', short: '智能体', icon: Sparkles, module: 'agent'},
  {path: '/me', label: '我的', short: '我的', icon: UserRound},
  {path: '/admin', label: '管理后台', short: '管理', icon: ShieldCheck},  // 只有管理员看得到
];
const current = (): Route => (NAV.find(n => n.path !== '/' && location.pathname.startsWith(n.path))?.path ?? '/');

export type Nav = (path: Route, query?: Record<string, string>) => void;

export default function App() {
  const [user, setUser] = useState<User | null>();
  const [platform, setPlatform] = useState<Platform>();
  const [route, setRoute] = useState<Route>(current());
  const [counts, setCounts] = useState<{for_me: number; filtered: number}>();

  const refresh = useCallback(async () => {
    const s = await api<{user: User | null; token: string}>('/auth/session');
    setToken(s.token);
    setUser(s.user);
    setPlatform(await api('/platform'));
  }, []);

  useEffect(() => { refresh().catch(() => setUser(null)); }, [refresh]);
  useEffect(() => {
    const back = () => setRoute(current());
    const lost = () => setUser(null);
    window.addEventListener('popstate', back);
    window.addEventListener('studypod:unauthorized', lost);
    return () => { window.removeEventListener('popstate', back); window.removeEventListener('studypod:unauthorized', lost); };
  }, []);
  useEffect(() => {
    if (user) api('/notices?limit=1').then(f => setCounts(f.counts)).catch(() => {});
  }, [user, route]);

  const nav: Nav = (path, query) => {
    const url = path + (query ? '?' + new URLSearchParams(query) : '');
    if (url !== location.pathname + location.search) history.pushState(null, '', url);
    setRoute(path);
    window.scrollTo({top: 0});
  };

  if (user === undefined) return <div className="sp-splash"><Logo size={44}/><LoaderCircle className="sp-spin"/></div>;
  if (!user) return <Login onDone={refresh}/>;

  const enabled = new Set(platform?.modules.map(m => m.id));
  const items = NAV.filter(n => (!n.module || enabled.has(n.module)) && (n.path !== '/admin' || user.admin));
  const papers = platform?.modules.find(m => m.id === 'papers');

  return <div className={'sp-app' + (route === '/papers' ? ' is-papers' : '') + (route === '/agent' ? ' is-agent' : '')}>
    <aside className="sp-sidebar">
      <div className="sp-brand-row">
        <a className="sp-brand" href="/" onClick={e => { e.preventDefault(); nav('/'); }}>
          <Logo size={36}/><span><strong>民大智学舱</strong><small>MUC STUDY POD</small></span>
        </a>
        {enabled.has('alerts') && <Bell nav={nav}/>}
      </div>
      <nav className="sp-nav">
        {items.filter(n => n.path !== '/me').map(n => <a key={n.path} href={n.path} className={(route === n.path ? 'active' : '') + (n.path === '/admin' ? ' sp-nav-admin' : '')}
          aria-current={route === n.path ? 'page' : undefined} onClick={e => { e.preventDefault(); nav(n.path); }}>
          <n.icon size={18}/><span>{n.label}</span>
          {n.path === '/notices' && counts ? <em title="为你筛选出的通知">{counts.for_me}</em> : route === n.path ? <i className="sp-nav-star" aria-hidden="true">✦</i> : null}
        </a>)}
      </nav>
      <a className={'sp-me' + (route === '/me' ? ' active' : '')} href="/me" onClick={e => { e.preventDefault(); nav('/me'); }}>
        <span className="sp-avatar">{user.display.slice(0, 1)}</span>
        <span><strong>{user.display}</strong><small>{user.campus === 'expired' ? '校园账号登录已过期' : profileText(user.profile) || '完善画像，推荐更准'}</small></span>
      </a>
      <p className="sp-disclaimer">非官方学生项目 · 信息以学校官网为准</p>
    </aside>

    <main className="sp-main">
      {route === '/' && <Home user={user} nav={nav} platform={platform} bell={enabled.has('alerts') ? <Bell nav={nav} light/> : null}/>}
      {route === '/notices' && <Notices user={user} llm={!!platform?.llm.available} canSchedule={enabled.has('schedule')}/>}
      {route === '/schedule' && <Schedule user={user} nav={nav}/>}
      {route === '/life' && <Life nav={nav}/>}
      {route === '/papers' && papers && <Suspense fallback={<div className="sp-loading"><LoaderCircle className="sp-spin"/>正在加载论文研读…</div>}>
        <Papers user={user} apiBase={papers.apiBase || '/api/papernest'} onLost={() => setUser(null)}/>
      </Suspense>}
      {route === '/agent' && <Agent user={user} nav={nav}/>}
      {route === '/me' && <Me user={user} platform={platform} onChange={refresh} onAdmin={() => nav('/admin')} onLogout={async () => { await api('/auth/logout', 'POST'); await refresh(); nav('/'); }}/>}
      {route === '/admin' && <Suspense fallback={<div className="sp-loading"><LoaderCircle className="sp-spin"/>正在加载管理后台…</div>}>
        <Admin user={user} platform={platform} onChange={refresh}/>
      </Suspense>}
    </main>

    <nav className="sp-tabbar" aria-label="主导航">
      {items.filter(n => n.path !== '/me' && n.path !== '/admin').map(n => <a key={n.path} href={n.path} className={route === n.path ? 'active' : ''} onClick={e => { e.preventDefault(); nav(n.path); }}>
        <n.icon size={21}/><span>{n.short}</span>
      </a>)}
    </nav>
  </div>;
}
