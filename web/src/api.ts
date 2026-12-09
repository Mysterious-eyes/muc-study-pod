let token = '';
export const TOKEN_HEADER = 'X-Hub-Token';
export function setToken(t: string) { token = t; }
export function getToken() { return token; }

export class ApiError extends Error { constructor(message: string, public status: number) { super(message); } }

export async function api<T = any>(path: string, method = 'GET', body?: unknown): Promise<T> {
  const res = await fetch('/api' + path, {
    method, credentials: 'same-origin',
    headers: {...(method !== 'GET' ? {[TOKEN_HEADER]: token} : {}), ...(body !== undefined ? {'Content-Type': 'application/json'} : {})},
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) {
    let message = '请求失败，请稍后再试';
    try { const d = await res.json(); message = typeof d.detail === 'string' ? d.detail : message; } catch { /* 非 JSON */ }
    if (res.status === 401 && !path.startsWith('/auth/')) window.dispatchEvent(new Event('studypod:unauthorized'));
    throw new ApiError(message, res.status);
  }
  return res.json();
}

export type Profile = {level?: string; grade?: string; campus?: string; college?: string; major?: string; interests?: string[]};
export type User = {id: string; name: string; display: string; admin: boolean; profile: Profile; campus: '' | 'ok' | 'expired'};
export type CampusAccount = {student_id: string; real_name: string; college: string; status: 'ok' | 'expired'; linked: string; checked: string; message: string};
export type Reason = {kind: string; text: string; delta: number};
export type Notice = {
  id: string; source: string; source_name: string; dept: string; title: string; url: string; published: string;
  summary: string; content?: string; attachments?: {name: string; url: string}[]; pinned: number; audience: string;
  score: number; base_score: number; tags: string[]; reasons: Reason[]; deadline: string; event_at: string;
  read: boolean; starred: boolean; feedback: string; for_me: boolean; ai_summary?: string; first_seen: string; restricted?: number;
};
export type NoticeFeed = {items: Notice[]; total: number; counts: {all: number; for_me: number; filtered: number}; tags: Record<string, number>};
export type Deadline = Notice & {due: string; due_kind: 'deadline' | 'event'};
export type Card = {type: 'notice' | 'deadline' | 'paper' | 'doc' | 'schedule'; id: string; title: string; meta: string; url?: string; deadline?: string};
export type AgentReply = {reply: string; steps: {tool: string; args: Record<string, unknown>; summary: string}[]; cards: Card[]; mode: 'llm' | 'rules'; notice?: string};
export type Platform = {name: string; modules: {id: string; name: string; icon: string; description: string; apiBase?: string; features?: string[]}[]; llm: {available: boolean; model: string; source?: 'admin' | 'env' | 'none'}; notice: string};

const WEEK = '日一二三四五六';
export function dayLabel(iso: string) {
  if (!iso) return '';
  const d = new Date(iso + 'T00:00:00');
  const today = new Date(); today.setHours(0, 0, 0, 0);
  const diff = Math.round((d.getTime() - today.getTime()) / 86400000);
  const rel = diff === 0 ? '今天' : diff === 1 ? '明天' : diff === 2 ? '后天' : diff > 0 ? `${diff} 天后` : `${-diff} 天前`;
  return `${d.getMonth() + 1}月${d.getDate()}日 周${WEEK[d.getDay()]} · ${rel}`;
}
export function daysUntil(iso: string) {
  const d = new Date(iso + 'T00:00:00'); const t = new Date(); t.setHours(0, 0, 0, 0);
  return Math.round((d.getTime() - t.getTime()) / 86400000);
}
export const profileText = (p: Profile) => [p.level, p.grade && `${p.grade}级`, p.campus && `${p.campus}校区`, p.college, p.major].filter(Boolean).join(' · ');

export type Weather = {ok: boolean; message?: string; campus: string; place: string; updated: string; stale?: boolean;
  now: {temp: number; feels: number; humidity: number; wind_level: number; text: string; icon: string; is_day: boolean};
  days: {date: string; text: string; icon: string; max: number; min: number; rain_prob: number; uv: number}[];
  aqi: {value: number; level: string; slug: string; advice: string; primary: string; pm25: number; pm10: number} | null;
  dress: {level: string; wear: string; tips: string[]}};
export type Pkg = {name: string; total: string; used: string; remain: string; total_gb: number | null; remain_gb: number | null; remain_pct: number | null; amount: number; bought: string; expire: string};
export type NetProduct = {name: string; billing: string; checkout_date: string; used: string; used_gb: number | null; online: string; logins: number;
  balance: string; charge: string; free_gb: number | null; free_left_gb: number | null; over_gb: number; free_left_pct: number | null;
  overage: string; scope: string; mode: 'default_free' | 'with_packages' | 'unlimited'; packages: Pkg[]};
export type NetworkData = {balance: number; status: string; arrears: string; identity: string; updated: string; products: NetProduct[]};
export type PowerData = {kwh: number; room: string; room_name: string; campus: string; level: 'critical' | 'warning' | 'healthy'; favorites: string[]; updated: string};
export type Trade = {time: string; merchant: string; summary: string; amount: number};
export type EcardData = {balance: number | null; month: {from: string; to: string; expense: number; income: number; count: number; recent: Trade[]}; updated: string};
export type Reading = {id: string; kwh: number; at: string; source: 'manual' | 'auto'};
export type Slot<T> = {data: T | null; stale: boolean; error: string};
export type Utilities = {demo?: boolean; linked: boolean; status: string; urls: {network: string; power: string; ecard: string};
  network: Slot<NetworkData>; ecard: Slot<EcardData>;
  power: Slot<PowerData> & {dorm: {campus: string; room: string; threshold: number}; last: Reading | null; readings: Reading[];
    estimate: {daily: number; days_left: number | null; based_on: string[]} | null; low: boolean; auto: boolean; steps: string[]}};
/** 把 "251.54 GB" 这类文字换成 GB 数值，用于进度条 */
export function gb(text: string): number | null {
  const m = /([\d.]+)\s*(TB|GB|MB|KB|B)/i.exec(text || '');
  if (!m) return null;
  const f: Record<string, number> = {TB: 1024, GB: 1, MB: 1 / 1024, KB: 1 / 1048576, B: 1 / 1073741824};
  return Number(m[1]) * f[m[2].toUpperCase()];
}
