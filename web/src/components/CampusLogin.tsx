import {useState} from 'react';
import {KeyRound, LoaderCircle, RefreshCw, ShieldCheck} from 'lucide-react';
import {api} from '../api';

type Result = {ok: boolean; captcha?: string; pending?: string; message?: string; name?: string};

/** 学号 + 统一认证密码登录（登录页）或绑定（“我的”页面）。验证码由本人输入，平台不识别验证码。 */
export default function CampusLogin({onDone, submitLabel = '登录', defaultId = ''}: {onDone: (name: string) => void | Promise<void>; submitLabel?: string; defaultId?: string}) {
  const [sid, setSid] = useState(defaultId);
  const [password, setPassword] = useState('');
  const [captcha, setCaptcha] = useState('');
  const [challenge, setChallenge] = useState<{image: string; pending: string; message: string}>();
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setError('');
    try {
      const r = await api<Result>('/auth/campus', 'POST', {student_id: sid.trim(), password, captcha, pending: challenge?.pending || ''});
      if (!r.ok && r.captcha) {
        setChallenge({image: r.captcha, pending: r.pending || '', message: r.message || '学校要求输入验证码'}); setCaptcha('');
        return;
      }
      setPassword(''); setChallenge(undefined); setCaptcha('');
      await onDone(r.name || '');
    } catch (err) {
      setError((err as Error).message); setChallenge(undefined); setCaptcha('');
    } finally { setBusy(false); }
  }

  return <form className="sp-campus-form" onSubmit={submit}>
    {error && <div className="sp-alert" role="alert">{error}</div>}
    <label className="sp-field">学号 / 工号<input inputMode="numeric" autoComplete="username" required maxLength={20} value={sid} onChange={e => setSid(e.target.value)} placeholder="统一身份认证账号"/></label>
    <label className="sp-field">统一认证密码<input type="password" autoComplete="current-password" required value={password} onChange={e => setPassword(e.target.value)} placeholder="与信息门户相同"/></label>
    {challenge && <div className="sp-captcha">
      <p className="sp-muted small">{challenge.message}（由你本人输入，平台不识别验证码）</p>
      <div><img src={challenge.image} alt="验证码"/><input value={captcha} onChange={e => setCaptcha(e.target.value)} required maxLength={8} placeholder="验证码" autoFocus/>
        <button type="button" className="sp-icon" title="换一张需重新提交" onClick={() => { setChallenge(undefined); setCaptcha(''); }}><RefreshCw size={15}/></button></div>
    </div>}
    <button className="sp-btn primary block" disabled={busy}>{busy ? <><LoaderCircle size={16} className="sp-spin"/>正在连接学校统一认证…</> : <><KeyRound size={16}/>{submitLabel}</>}</button>
    <p className="sp-privacy"><ShieldCheck size={14}/>密码只用于这一次登录，按学校登录页的方式加密后直接提交给统一认证，平台不保存密码；只加密保存学校返回的登录状态，用来读取你本人的门户通知、课表、网费、宿舍电量和校园卡，可随时在“我的”页面解除。</p>
  </form>;
}
