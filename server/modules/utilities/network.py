"""校园网（move.muc.edu.cn）：余额、账号状态、本期流量、免费额度和已购流量包。

先按校园网自助前端的方式请求 JSON（带 X-Requested-With，返回 {e: 0, d: {...}}）；
学校改版或 JSON 取不到时，退回解析账户页脚本里的 accountInfo / list。
免费额度和流量包分开展示、不相加：学校的计费口径里本期用量和流量包用量可能重叠（参考 muc-campus-hub 的交接说明）。
证件号、手机号、邮箱、密保问题等字段一律不取。
"""
from __future__ import annotations

import json
import re

NETWORK_URL = 'https://move.muc.edu.cn/srun/wap/srun/index'
LOGIN_URL = 'https://move.muc.edu.cn/uc/wap/login?redirect=https%3A%2F%2Fmove.muc.edu.cn%2Fsite%2FshenLan%2FflowMsg'
REFERER = 'https://move.muc.edu.cn/site/shenLan/flowMsg'
UNITS = {'': -3, 'K': -2, 'M': -1, 'G': 0, 'T': 1, 'P': 2}


def num(v) -> float | None:
    m = re.search(r'-?\d+(\.\d+)?', str(v if v is not None else ''))
    return float(m.group()) if m else None


def gb(text) -> float | None:
    """“251.54 GB” → 251.54；“512 MB” → 0.5。"""
    if isinstance(text, (int, float)):
        return float(text)
    m = re.fullmatch(r'\s*(\d+(?:\.\d+)?)\s*([KMGTP]?)(?:i?B)?\s*', str(text or ''), re.I)
    return round(float(m.group(1)) * 1024 ** UNITS[m.group(2).upper()], 2) if m else None


def billing(raw: str) -> dict:
    """“免费策略---免费70GB---1GB1元（超出70GB）---校内流量” → 免费额度、超出计费、范围。"""
    raw = str(raw or '').strip()
    parts = [p.strip() for p in re.split(r'-{2,}', raw) if p.strip()]
    unlimited = bool(re.search(r'不限[量流]|包月不限', raw))
    m = re.search(r'免费\s*(\d+(?:\.\d+)?)\s*G(?:B)?(?![A-Za-z])', raw, re.I)
    free = float(m.group(1)) if m else (70.0 if '免费策略' in raw and not unlimited else None)  # 学生默认免费 70GB
    return {'label': parts[0] if parts else '', 'free_gb': free, 'unlimited': unlimited,
            'overage': next((p for p in parts if re.search(r'元|超出|计费', p)), ''),
            'scope': next((p for p in parts if re.search(r'校内|校外|全网', p)), '')}


def _pct(part: float | None, whole: float | None) -> float | None:
    return round(max(0.0, min(100.0, part / whole * 100)), 1) if part is not None and whole else None


def product(it: dict) -> dict:
    b = billing(it.get('billing_name'))
    used = gb(it.get('sum_bytes'))
    free = b['free_gb']
    free_left = round(max(0.0, free - used), 2) if free is not None and used is not None else None
    packages = []
    for p in it.get('package') or []:
        if not isinstance(p, dict):
            continue
        total, used_p, remain = gb(p.get('bytes')), gb(p.get('used_bytes')), gb(p.get('remain_bytes'))
        if remain is None and total is not None and used_p is not None:
            remain = round(max(0.0, total - used_p), 2)
        packages.append({'name': p.get('package_name') or '流量包', 'total': p.get('bytes') or '', 'used': p.get('used_bytes') or '',
                         'remain': p.get('remain_bytes') or '', 'total_gb': total, 'remain_gb': remain,
                         'remain_pct': _pct(remain, total), 'amount': num(p.get('amount')) or 0,
                         'bought': p.get('add_time') or '', 'expire': p.get('expire_time') or ''})
    return {
        'name': it.get('products_name') or '校园网', 'billing': it.get('billing_name') or '', 'checkout_date': it.get('checkout_date') or '',
        'used': it.get('sum_bytes') or '', 'used_gb': used, 'online': it.get('sum_seconds') or '', 'logins': it.get('sum_times') or 0,
        'balance': it.get('user_balance') or '', 'charge': it.get('user_charge') or '',
        'free_gb': free, 'free_left_gb': free_left, 'over_gb': round(max(0.0, used - free), 2) if free is not None and used is not None else 0,
        'free_left_pct': _pct(free_left, free), 'overage': b['overage'], 'scope': b['scope'],
        'mode': 'unlimited' if b['unlimited'] else 'with_packages' if packages else 'default_free',
        'packages': packages,
    }


def _result(acct: dict, items: list, identity: str = '') -> dict:
    return {'balance': num(acct.get('balance')) or 0.0, 'status': acct.get('user_available') or '',
            'arrears': acct.get('user_status') or '', 'identity': identity,
            'products': [product(i) for i in items if isinstance(i, dict)]}


def parse_json(payload: dict) -> dict:
    if not isinstance(payload, dict) or str(payload.get('e')) != '0' or not isinstance(payload.get('d'), dict):
        raise ValueError(str((payload or {}).get('m') or '校园网接口返回异常'))
    d = payload['d']
    role = ((d.get('userInfo') or {}).get('role') or {})
    return _result(d.get('accountInfo') or {}, d.get('data') or d.get('list') or [], str(role.get('identity') or ''))


# ---------- 兜底：解析账户页 ----------
def _balanced(text: str, start: int) -> str:
    """从 text[start]（{ 或 [）开始取出配平的 JSON 片段，跳过字符串里的括号。"""
    pairs = {'{': '}', '[': ']'}
    stack, in_str, esc = [], False, False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == '\\':
                esc = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch in pairs:
            stack.append(pairs[ch])
        elif stack and ch == stack[-1]:
            stack.pop()
            if not stack:
                return text[start:i + 1]
    raise ValueError('不完整的 JSON')


def _js_value(html: str, name: str):
    m = re.search(r'\b' + name + r'\s*:\s*([\[{])', html)
    if not m:
        raise ValueError(f'网费页面里没有找到 {name}')
    return json.loads(_balanced(html, m.start(1)))


def parse_html(html: str) -> dict:
    items = _js_value(html, 'list')
    return _result(_js_value(html, 'accountInfo'), items if isinstance(items, list) else [])


async def fetch(session) -> dict:
    """session 是 campus.Session。"""
    await session.sso(LOGIN_URL)  # 用统一认证换校园网自助的会话
    r = await session.client.get(NETWORK_URL, headers={'Accept': 'application/json, text/plain, */*',
                                                       'X-Requested-With': 'XMLHttpRequest', 'Referer': REFERER})
    if r.status_code == 200 and r.text.lstrip().startswith('{'):
        try:
            return parse_json(r.json())
        except ValueError:
            pass
    return parse_html((await session.sso(NETWORK_URL)).text)
