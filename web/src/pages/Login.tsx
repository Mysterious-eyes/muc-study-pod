import {useState} from 'react';
import {BookOpen, CalendarClock, CloudSun, Filter, Sparkles, Wifi} from 'lucide-react';
import {api, type Profile} from '../api';
import Logo from '../components/Logo';
import ProfileFields from '../components/ProfileFields';
import CampusLogin from '../components/CampusLogin';
import {StarChartOverlay, StarSpark} from '../components/WeatherSketch';

const FEATURES = [
  {icon: Filter, title: '只看和你有关的通知', text: '汇总信息门户各通知栏和教务处、研究生院、就业网等官网，过滤掉采购、人事等教职工公告。'},
  {icon: CalendarClock, title: '课表和截止日期在一个日历', text: '自动同步研究生课表，从通知正文识别报名、提交截止时间，一键导入手机日历。'},
  {icon: Wifi, title: '网费电费随手查', text: '校园网流量、丰台宿舍剩余电量、校园卡余额和本月消费自动查询；电量快用完时提醒。'},
  {icon: CloudSun, title: '天气与穿衣', text: '按校区给出实时天气、空气质量和穿衣出行建议。'},
  {icon: BookOpen, title: '论文研读工作台', text: '集成知阅 PaperNest：每日论文、PDF 精读、划词翻译、笔记与专题导图。'},
  {icon: Sparkles, title: '校园智能体', text: '用一句话问通知、查课表、看网费，回答都能追溯到原文。'},
];

export default function Login({onDone}: {onDone: () => Promise<void>}) {
  const [mode, setMode] = useState<'campus' | 'login' | 'register'>('campus');
  const [name, setName] = useState('');
  const [password, setPassword] = useState('');
  const [profile, setProfile] = useState<Profile>({level: '本科', campus: '海淀'});
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const register = mode === 'register';

  async function submit(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setError('');
    try {
      await api('/auth/' + (register ? 'register' : 'login'), 'POST', {name, password, profile});
      setPassword('');
      await onDone();
    } catch (err) { setError((err as Error).message); } finally { setBusy(false); }
  }

  return <div className="sp-login">
    <section className="sp-login-hero">
      <StarChartOverlay/>
      <div className="sp-login-brand"><Logo size={42}/><div><strong>民大智学舱</strong><small>中央民族大学学生的学习平台</small></div></div>
      <div className="sp-login-copy">
        <span className="sp-login-kicker"><StarSpark size={11}/>MUC STUDY POD · 书院星穹工作台</span>
        <h1>把学校的消息、<br/>你的课表和论文，<br/>放在一个地方。</h1>
      </div>
      <ul>{FEATURES.map(f => <li key={f.title}><span><f.icon size={18}/></span><div><strong>{f.title}</strong><p>{f.text}</p></div></li>)}</ul>
      <p className="sp-login-note">非官方学生项目。通知来自信息门户和学校各部门网站，以原文为准。</p>
    </section>
    <div className="sp-login-pane">
      <section className="sp-login-card">
      <div className="sp-seg" role="tablist">
        <button role="tab" aria-selected={mode === 'campus'} className={mode === 'campus' ? 'on' : ''} onClick={() => { setMode('campus'); setError(''); }}>学号登录</button>
        <button role="tab" aria-selected={mode !== 'campus'} className={mode !== 'campus' ? 'on' : ''} onClick={() => { setMode('login'); setError(''); }}>本地账号</button>
      </div>
      {mode === 'campus' ? <>
        <h2>用统一身份认证登录</h2>
        <p className="sp-muted">登录后自动读取信息门户通知、课表、网费电费和校园卡。</p>
        <CampusLogin onDone={() => onDone()}/>
      </> : <>
        <h2>{register ? '创建本地账号' : '本地账号登录'}</h2>
        <p className="sp-muted">{register ? '不绑定学校账号也能用：只看公开网站的通知，网费和课表需要之后在“我的”页面绑定。' : '演示或不方便用学号时使用。'}</p>
        {error && <div className="sp-alert" role="alert">{error}</div>}
        <form onSubmit={submit}>
          <label className="sp-field">用户名<input autoComplete="username" required maxLength={24} value={name} onChange={e => setName(e.target.value)} placeholder="2–24 位"/></label>
          <label className="sp-field">密码<input type="password" autoComplete={register ? 'new-password' : 'current-password'} required minLength={register ? 8 : 1} value={password} onChange={e => setPassword(e.target.value)} placeholder={register ? '至少 8 位，别用统一认证密码' : ''}/></label>
          {register && <ProfileFields value={profile} onChange={setProfile}/>}
          <button className="sp-btn primary block" disabled={busy}>{busy ? '请稍候…' : register ? '注册并进入' : '登录'}</button>
        </form>
        <button className="sp-link" onClick={() => { setMode(register ? 'login' : 'register'); setError(''); }}>{register ? '已有本地账号？去登录' : '没有账号？注册一个本地账号'}</button>
      </>}
      </section>
    </div>
  </div>;
}
