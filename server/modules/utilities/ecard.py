"""校园一卡通（ecardvx.muc.edu.cn）：余额、本月消费/入账合计、最近交易。

移植自 muc-campus-hub（Gemini 编写，见其 HANDOVER.md 第 3.4 节）：
统一认证单点登录 /home/byCasLoging，跳转地址里带回 openid（在那一跳停下）；
一卡通网页把请求和响应放在 datajson 字段里：前 16 位是打乱顺序的随机密钥，后面是 AES-128-ECB 密文，
这里按网页同样的规则加解密。

相对原实现的改进：原实现只取第一页 50 条流水就当作“本月合计”，月内交易多时会少算；这里翻页取全月（最多 8 页）。
交易明细只缓存给本人看，不进入事件总线和知识库。
"""
from __future__ import annotations

import base64
import json
import re
import secrets
import time
from datetime import date
from urllib.parse import unquote

from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from server.kernel import campus

ENTRY = 'https://ecardvx.muc.edu.cn/home/byCasLoging'
ORIGIN = 'https://ecardvx.muc.edu.cn'
KEY_CHARS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789'
HEADERS = {'Accept': 'application/json, text/plain, */*', 'x-requested-with': 'XMLHttpRequest', 'session-type': 'uniapp',
           'isWechatApp': 'true', 'orgid': '2', 'Referer': ORIGIN + '/'}
PAGE_SIZE, MAX_PAGES = 50, 8
OPENID_TTL = 20 * 60
_openid: dict[str, tuple[str, float]] = {}


def handle_key(key16: str, encrypt: bool) -> str:
    if encrypt:
        return (key16[10:] + key16[:10])[::-1]
    rev = key16[::-1]
    return rev[6:] + rev[:6]


def encrypt(payload, key: str | None = None) -> str:
    key = key or ''.join(secrets.choice(KEY_CHARS) for _ in range(16))
    plain = payload if isinstance(payload, str) else json.dumps(payload, separators=(',', ':'), ensure_ascii=False)
    padder = padding.PKCS7(128).padder()
    data = padder.update(plain.encode('utf-8')) + padder.finalize()
    enc = Cipher(algorithms.AES(key.encode()), modes.ECB()).encryptor()
    return handle_key(key, True) + base64.b64encode(enc.update(data) + enc.finalize()).decode()


def decrypt(datajson: str):
    if not isinstance(datajson, str) or len(datajson) <= 16:
        raise ValueError('无效的一卡通加密数据')
    key = handle_key(datajson[:16], False)
    dec = Cipher(algorithms.AES(key.encode()), modes.ECB()).decryptor()
    raw = dec.update(base64.b64decode(datajson[16:])) + dec.finalize()
    unpadder = padding.PKCS7(128).unpadder()
    text = (unpadder.update(raw) + unpadder.finalize()).decode('utf-8').strip()
    return json.loads(text) if text[:1] in '{[' else text


def summarize(rows: list[dict]) -> dict:
    expense = income = 0.0
    trades = []
    for row in rows:
        m = re.search(r'-?\d+(\.\d+)?', str(row.get('txamt') if row.get('txamt') is not None else ''))
        amt = float(m.group()) if m else 0.0
        if amt < 0:
            expense += -amt
        else:
            income += amt
        trades.append({'time': str(row.get('txdate') or ''), 'merchant': str(row.get('mername') or row.get('summary') or ''),
                       'summary': str(row.get('summary') or row.get('txname') or '消费'), 'amount': round(amt, 2)})
    trades.sort(key=lambda t: t['time'], reverse=True)
    return {'expense': round(expense, 2), 'income': round(income, 2), 'count': len(trades), 'recent': trades[:20]}


async def _openid_for(session, user_id: str, force: bool = False) -> str:
    hit = _openid.get(user_id)
    if hit and not force and time.monotonic() - hit[1] < OPENID_TTL:
        return hit[0]
    r = await session.sso(ENTRY, stop=lambda nxt: 'openid=' in nxt)
    target = r.headers.get('location', '') if r.is_redirect else str(r.url)
    m = re.search(r'[?&#]openid=([^&#]+)', target)
    if not m:
        raise campus.CampusError('一卡通没有返回身份标识，请稍后再试')
    _openid[user_id] = (unquote(m.group(1)), time.monotonic())
    return _openid[user_id][0]


async def _call(session, method: str, path: str, openid: str, payload: dict):
    body = {'openid': openid, 'orgid': '2', **payload}
    if method == 'POST':
        r = await session.client.post(f'{ORIGIN}{path}', params={'openid': openid},
                                      content=json.dumps({'datajson': encrypt(body)}, separators=(',', ':')),
                                      headers={**HEADERS, 'Content-Type': 'application/json', 'Origin': ORIGIN})
    else:
        r = await session.client.get(f'{ORIGIN}{path}', params={'datajson': encrypt(body)}, headers=HEADERS)
    if r.status_code in (401, 403) or not r.text.lstrip().startswith('{'):
        raise campus.SessionExpired('一卡通会话已过期')
    if r.status_code != 200:
        raise campus.CampusError(f'一卡通暂时不可用（HTTP {r.status_code}）')
    raw = r.json()
    return decrypt(raw['datajson']) if isinstance(raw, dict) and raw.get('datajson') else raw


async def fetch(session, user_id: str, today: date | None = None) -> dict:
    today = today or date.today()
    begin, end = today.replace(day=1).isoformat(), today.isoformat()
    for attempt in range(2):
        openid = await _openid_for(session, user_id, force=bool(attempt))
        try:
            card = ((await _call(session, 'POST', '/cardpay/openCardPay', openid, {})).get('data') or {}).get('cardPay') or {}
            rows: list[dict] = []
            try:
                for page in range(MAX_PAGES):
                    res = await _call(session, 'GET', '/selftrade/queryCardSelfTradeList', openid,
                                      {'beginDate': begin, 'endDate': end, 'tradeType': '-1', 'pageSize': PAGE_SIZE, 'pageNumber': page})
                    data = res.get('data') if isinstance(res, dict) else None
                    batch = data.get('data') if isinstance(data, dict) else data
                    batch = batch if isinstance(batch, list) else []
                    rows += batch
                    if len(batch) < PAGE_SIZE:
                        break
            except (campus.CampusError, ValueError):
                pass  # 流水取不到也保留余额
            m = re.search(r'-?\d+(\.\d+)?', str(card.get('cardbal') if card.get('cardbal') is not None else ''))
            return {'balance': float(m.group()) if m else None, 'month': {'from': begin, 'to': end, **summarize(rows)}}
        except campus.SessionExpired:
            if attempt:
                raise campus.CampusError('一卡通会话异常，请稍后再试')
    raise campus.CampusError('一卡通会话异常，请稍后再试')
