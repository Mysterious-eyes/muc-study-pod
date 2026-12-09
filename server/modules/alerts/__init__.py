"""订阅与推送：学生选择关心的分类/关键词，新通知到达时提醒。

事件驱动：本模块订阅 notices.new（新通知汇总）和 notify（其他模块的单条提醒，如电量不足），
与这些模块之间没有 import 依赖。
渠道：
- 站内通知（默认开启，铃铛里查看）
- 邮件：部署者配置 SMTP（STUDYPOD_SMTP_*）后，学生填自己的邮箱即可
- 企业微信群机器人：学生自己在群里添加机器人，把 webhook 地址填进来（只允许 qyapi.weixin.qq.com）
每轮抓取对每位同学最多发一条汇总，避免刷屏。
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import secrets
import smtplib
from datetime import datetime, timezone
from email.message import EmailMessage
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, HTTPException, Request

from server.kernel import auth, campus, db
from server.kernel.module import Kernel, Module

log = logging.getLogger('studypod.alerts')
router = APIRouter(prefix='/api/alerts')
DEFAULT_RULE = {'tags': [], 'keywords': [], 'min_score': 70, 'email': '', 'wecom': '', 'enabled': True}
WECOM_HOST = 'qyapi.weixin.qq.com'
SMTP = {k: os.environ.get('STUDYPOD_SMTP_' + k.upper(), '') for k in ('host', 'port', 'user', 'password', 'sender')}
_kernel: Kernel | None = None


def init() -> None:
    with db.connect() as c:
        c.executescript('''
        CREATE TABLE IF NOT EXISTS alert_rules(user_id TEXT PRIMARY KEY, rule TEXT, updated TEXT);
        CREATE TABLE IF NOT EXISTS notifications(
          id TEXT PRIMARY KEY, user_id TEXT, title TEXT, body TEXT, url TEXT DEFAULT '', ref TEXT DEFAULT '',
          created TEXT, read INTEGER DEFAULT 0);
        CREATE INDEX IF NOT EXISTS notifications_user ON notifications(user_id, created DESC);
        ''')


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def get_rule(user_id: str) -> dict:
    with db.connect() as c:
        r = c.execute('SELECT rule FROM alert_rules WHERE user_id=?', (user_id,)).fetchone()
    return {**DEFAULT_RULE, **(json.loads(r['rule']) if r else {})}


def clean_rule(body: dict) -> dict:
    rule = dict(DEFAULT_RULE)
    rule['tags'] = [str(t)[:12] for t in (body.get('tags') or []) if str(t).strip()][:13]
    rule['keywords'] = [str(k).strip()[:16] for k in (body.get('keywords') or []) if str(k).strip()][:20]
    try:
        rule['min_score'] = max(0, min(100, int(body.get('min_score', 70))))
    except (TypeError, ValueError):
        pass
    email = str(body.get('email') or '').strip()
    if email and not re.fullmatch(r'[^@\s]{1,64}@[^@\s]{1,190}\.[A-Za-z]{2,}', email):
        raise HTTPException(400, '邮箱格式不正确')
    rule['email'] = email
    wecom = str(body.get('wecom') or '').strip()
    if wecom:
        u = urlparse(wecom)
        if u.scheme != 'https' or u.hostname != WECOM_HOST or not u.path.startswith('/cgi-bin/webhook/send'):
            raise HTTPException(400, '企业微信机器人地址应以 https://qyapi.weixin.qq.com/cgi-bin/webhook/send 开头')
    rule['wecom'] = wecom
    rule['enabled'] = bool(body.get('enabled', True))
    return rule


def matches(rule: dict, n: dict) -> str:
    """返回命中原因（空字符串表示不推送）。不看个人画像，只看订阅规则和与用户无关的基础分。"""
    if not rule['enabled'] or n.get('audience') == 'staff':
        return ''
    text = n['title'] + ' ' + (n.get('summary') or '')
    for k in rule['keywords']:
        if k in text:
            return f'关键词“{k}”'
    hit = [t for t in (n.get('tags') or []) if t in rule['tags']]
    if rule['tags'] and not hit:
        return ''
    if (n.get('base_score') or 0) < rule['min_score']:
        return ''
    return f'分类“{hit[0]}”' if hit else f'相关度 {n.get("base_score")}'


def _digest(items: list[tuple[dict, str]]) -> tuple[str, str]:
    title = f'有 {len(items)} 条新通知可能与你有关' if len(items) > 1 else '新通知：' + items[0][0]['title'][:40]
    lines = []
    for n, why in items[:8]:
        due = f'（截止 {n["deadline"]}）' if n.get('deadline') else ''
        lines.append(f'· {n["title"]}{due} —— {n.get("source_name", "")}，{why}')
    if len(items) > 8:
        lines.append(f'……另有 {len(items) - 8} 条，打开民大智学舱查看')
    return title, '\n'.join(lines)


def _send_email(to: str, title: str, body: str) -> None:
    if not (SMTP['host'] and SMTP['sender']):
        return
    msg = EmailMessage()
    msg['Subject'], msg['From'], msg['To'] = f'[民大智学舱] {title}', SMTP['sender'], to
    msg.set_content(body + '\n\n（非官方学生项目，信息以学校官网为准。可在“我的 → 订阅与推送”中关闭。）')
    port = int(SMTP['port'] or 465)
    with (smtplib.SMTP_SSL if port == 465 else smtplib.SMTP)(SMTP['host'], port, timeout=15) as s:
        if port != 465:
            s.starttls()
        if SMTP['user']:
            s.login(SMTP['user'], SMTP['password'])
        s.send_message(msg)


async def _send_wecom(url: str, title: str, body: str) -> None:
    async with httpx.AsyncClient(timeout=10, follow_redirects=False) as client:
        r = await client.post(url, json={'msgtype': 'markdown', 'markdown': {'content': f'**{title}**\n{body}'}})
        r.raise_for_status()


async def deliver(user_id: str, rule: dict, title: str, body: str, url: str = '', ref: str = '') -> dict:
    """写站内通知，并按规则发邮件/企业微信。返回各渠道结果，渠道失败不影响站内通知。"""
    with db.connect() as c:
        c.execute('INSERT INTO notifications(id,user_id,title,body,url,ref,created) VALUES(?,?,?,?,?,?,?)',
                  (secrets.token_hex(8), user_id, title, body, url, ref, _now()))
    result = {'inapp': 'ok'}
    if rule.get('email'):
        try:
            if not SMTP['host']:
                result['email'] = '管理员未配置邮件服务'
            else:
                await asyncio.to_thread(_send_email, rule['email'], title, body)
                result['email'] = 'ok'
        except Exception as exc:  # noqa: BLE001  渠道错误只记录
            log.warning('邮件发送失败：%s', exc.__class__.__name__)
            result['email'] = f'发送失败（{exc.__class__.__name__}）'
    if rule.get('wecom'):
        try:
            await _send_wecom(rule['wecom'], title, body)
            result['wecom'] = 'ok'
        except Exception as exc:  # noqa: BLE001
            log.warning('企业微信推送失败：%s', exc.__class__.__name__)
            result['wecom'] = f'发送失败（{exc.__class__.__name__}）'
    return result


async def on_new_notices(payload: dict) -> None:
    notices = payload.get('notices') or []
    if not notices:
        return
    for uid in auth.all_user_ids():
        rule = get_rule(uid)
        portal_ok = campus.account(uid) is not None  # 门户通知只推给绑定了校园账号的同学
        hits = [(n, why) for n in notices if (portal_ok or not n.get('restricted')) and (why := matches(rule, n))]
        if hits:
            title, body = _digest(hits)
            await deliver(uid, rule, title, body, url=hits[0][0]['url'] if len(hits) == 1 else '', ref=','.join(n['id'] for n, _ in hits[:20]))


@router.get('/rules')
async def rules_get(request: Request):
    return {'rule': get_rule(request.state.user['id']), 'email_available': bool(SMTP['host'] and SMTP['sender'])}


@router.put('/rules')
async def rules_put(request: Request):
    rule = clean_rule(await request.json())
    with db.connect() as c:
        c.execute('INSERT INTO alert_rules VALUES(?,?,?) ON CONFLICT(user_id) DO UPDATE SET rule=excluded.rule, updated=excluded.updated',
                  (request.state.user['id'], json.dumps(rule, ensure_ascii=False), _now()))
    return {'rule': rule}


@router.post('/test')
async def test(request: Request):
    user = request.state.user
    return await deliver(user['id'], get_rule(user['id']), '测试推送', '这是一条测试消息：订阅设置已生效。')


@router.get('/notifications')
async def notifications(request: Request, limit: int = 30):
    with db.connect() as c:
        rows = [dict(r) for r in c.execute('SELECT * FROM notifications WHERE user_id=? ORDER BY created DESC LIMIT ?',
                                           (request.state.user['id'], min(limit, 100)))]
        unread = c.execute('SELECT COUNT(*) FROM notifications WHERE user_id=? AND read=0', (request.state.user['id'],)).fetchone()[0]
    return {'items': rows, 'unread': unread}


@router.post('/notifications/read')
async def mark_read(request: Request):
    body = await request.json()
    ids = [str(i) for i in (body.get('ids') or [])][:100]
    with db.connect() as c:
        if ids:
            c.execute(f'UPDATE notifications SET read=1 WHERE user_id=? AND id IN ({",".join("?" * len(ids))})', (request.state.user['id'], *ids))
        else:
            c.execute('UPDATE notifications SET read=1 WHERE user_id=?', (request.state.user['id'],))
    return {'ok': True}


async def startup(kernel: Kernel):
    global _kernel
    _kernel = kernel
    init()
    kernel.bus.subscribe('notices.new', on_new_notices)
    kernel.bus.subscribe('notify', on_notify)


async def on_notify(payload: dict) -> None:
    """其他模块的单条提醒（如宿舍电量低、网费欠费）：按本人的渠道设置投递，同一件事 12 小时内只提醒一次。"""
    uid, ref = payload.get('user_id'), str(payload.get('ref') or '')[:80]
    if not uid or not payload.get('title'):
        return
    with db.connect() as c:
        recent = c.execute("SELECT 1 FROM notifications WHERE user_id=? AND ref=? AND created>?",
                           (uid, ref, datetime.fromtimestamp(datetime.now(timezone.utc).timestamp() - 12 * 3600, timezone.utc)
                            .isoformat(timespec='seconds'))).fetchone()
    if recent:
        return
    await deliver(uid, get_rule(uid), str(payload['title'])[:60], str(payload.get('body') or '')[:500],
                  url=str(payload.get('url') or ''), ref=ref)


def create() -> Module:
    return Module(id='alerts', name='订阅推送', icon='bell', order=40,
                  description='按分类和关键词订阅，新通知到达时站内提醒，可选邮件、企业微信群机器人。',
                  router=router, startup=startup)
