"""宿舍剩余电量：学校签约的缴费平台（正元移动缴费，zymzdx.mp.sinojy.cn），目前支持丰台校区。

移植自 muc-campus-hub（Gemini 编写，见其 HANDOVER.md 第 3.3 节），流程与缴费平台网页完全一致：
统一认证单点登录 → firstInterFace（拿 sessionToken、商户号）→ getUserBaseInfo（拿 userInfoId）
→ typeList / merMapList（找到本校区的充值项目）→ selectAndCheckOrder（网页上“输入宿舍号点下一步”那一步，返回电表读数）。

缴费平台网页给每个请求加四个请求头，其中 token = md5(固定串 + md5(rand 后 6 位 + md5(请求体)))，
这里按网页脚本同样的算法生成。只调用上面这些查询接口，从不调用下单、支付相关接口；
查询频率与网页手动查询相当（缓存 30 分钟，手动刷新至少间隔 1 分钟）。
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import time

from server.kernel import campus

CAS_ENTRY = 'https://sso.mp.sinojy.cn/commonThirdAuthorize/CAS?domain=zymzdx.mp.sinojy.cn'
DOMAIN = 'zymzdx.mp.sinojy.cn'
ORIGIN = 'https://' + DOMAIN
ALLOW = ('mp.sinojy.cn',)
SALT = 'hgf434h767s3r56f'  # 缴费平台网页脚本里的固定串
ALNUM = 'abcdefghijklmnopqrstuvwxyz0123456789'
STATE_TTL = 20 * 60
_state: dict[str, dict] = {}  # user_id → {session_token, merchant_id, user_info_id, units, favorites, at}


class Unsupported(campus.CampusError):
    pass


def md5(text: str) -> str:
    return hashlib.md5(text.encode('utf-8')).hexdigest()


def dumps(obj) -> str:
    """与浏览器 JSON.stringify 一致：无空格、不转义中文。签名和发送必须用同一个字符串。"""
    return json.dumps(obj, separators=(',', ':'), ensure_ascii=False)


def sign(body: str | None, session_token: str = '', rand: str | None = None) -> dict:
    rand = rand or ''.join(secrets.choice(ALNUM) for _ in range(13))
    token = md5(SALT + md5(rand[-6:] + md5(body))) if body is not None else ''
    return {'requestSiteDomain': DOMAIN, 'rand': rand, 'token': token, 'sessionToken': session_token or '',
            'requestid': '403' + str(int(time.time() * 1000))[-5:] + str(10000 + secrets.randbelow(90000))}


def normalize_room(value: str) -> str | None:
    """兼容全角横杠和空格：“ 1 － 2 - 1203 ” → “1-2-1203”。"""
    cleaned = re.sub(r'\s*[-－–—]\s*', '-', str(value or '').strip())
    return cleaned if re.fullmatch(r'\d{1,6}-\d{1,6}-\d{1,12}', cleaned) else None


def parse(payload: dict, room: str = '') -> dict:
    if not isinstance(payload, dict) or payload.get('type') != 'S' or not payload.get('datajson'):
        raise campus.CampusError(str((payload or {}).get('message') or '缴费平台没有查到这个宿舍，请核对宿舍号（楼-层-房间）'))
    d = payload['datajson']
    kwh, name = None, ''
    for dev in d.get('deviceInfo') or []:
        name = name or dev.get('nameValue') or ''
        for info in dev.get('infos') or []:
            if info.get('key') == 'RemainEnergy' or re.fullmatch(r'\s*当前剩余\s*[（(]度[）)]\s*', info.get('keyName') or ''):
                v = re.search(r'-?\d+(\.\d+)?', str(info.get('keyValue') or ''))
                if v:
                    kwh = float(v.group())
    if kwh is None:
        raise campus.CampusError('缴费平台返回了数据，但没有剩余电量这一项')
    return {'kwh': kwh, 'room': d.get('custRechNo') or room, 'room_name': name or d.get('custRechNo') or room,
            'campus': d.get('rechUnitName') or '', 'level': 'critical' if kwh < 20 else 'warning' if kwh < 50 else 'healthy'}


async def _post(session, st: dict, path: str, body: dict, referer: str) -> dict:
    text = dumps(body)
    r = await session.client.post(ORIGIN + path, content=text.encode('utf-8'), headers={
        'Content-Type': 'application/json', 'Accept': 'application/json, text/plain, */*', 'Origin': ORIGIN,
        'Referer': referer, **sign(text, st.get('session_token', ''))})
    if r.status_code != 200 or not r.text.lstrip().startswith('{'):
        raise campus.CampusError(f'缴费平台暂时不可用（HTTP {r.status_code}）')
    return r.json()


async def _get(session, st: dict, path: str, referer: str) -> dict:
    r = await session.client.get(ORIGIN + path, headers={'Accept': 'application/json, text/plain, */*', 'Referer': referer,
                                                         **sign(None, st.get('session_token', ''))})
    if r.status_code != 200 or not r.text.lstrip().startswith('{'):
        raise campus.CampusError(f'缴费平台暂时不可用（HTTP {r.status_code}）')
    return r.json()


async def _establish(session) -> dict:
    r = await session.sso(CAS_ENTRY, allow=ALLOW)
    if (r.url.host or '') != DOMAIN:
        raise campus.CampusError('缴费平台的统一认证跳转异常，请稍后再试')
    page = str(r.url)
    st: dict = {'session_token': ''}
    init = await _post(session, st, '/api/pageService/firstInterFace',
                       {'domain': DOMAIN, 'isPayReturn': None, 'merSwicthKeyArray': [], 'ssoType': 'true', 'url_data': ''}, page)
    st['session_token'] = init.get('sessionToken') or (init.get('data_json') or {}).get('sessionToken') or ''
    if not st['session_token']:
        raise campus.CampusError('缴费平台没有返回会话，请稍后再试')
    st['merchant_id'] = int(init.get('current_merchant_id') or 114982)
    user = (await _get(session, st, '/api/user/getUserBaseInfo', page)).get('data_json') or {}
    if not user.get('userInfoId'):
        raise campus.CampusError('缴费平台没有返回用户信息')
    st['user_info_id'] = int(user['userInfoId'])
    st['units'], st['favorites'] = [], []
    try:  # 找到各校区的电费充值项目；失败时用已验证的丰台默认值
        types = (await _post(session, st, '/api/rechargeMobileService/typeList',
                             {'merchantId': st['merchant_id'], 'userInfoId': st['user_info_id'], 'rechChargeTypeId': '371'},
                             ORIGIN + '/SL321200?ssoType=true')).get('datajson') or []
        for t in (types if isinstance(types, list) else [])[:4]:  # 电费项目通常只有一两个，最多看 4 个
            maps = (await _post(session, st, '/api/rechargeMobileService/merMapList',
                                {'merchantId': st['merchant_id'], 'rechTypeId': str(t.get('id'))},
                                ORIGIN + '/SL321200?ssoType=true')).get('datajson') or {}
            for arr in maps.values() if isinstance(maps, dict) else []:
                for item in arr if isinstance(arr, list) else []:
                    bill = item.get('rechBillMobile') or {}
                    if bill.get('id'):
                        st['units'].append({'id': int(bill['id']), 'name': item.get('rechUnitName') or bill.get('rechUnitName') or '',
                                            'type': t.get('rechTypeName') or '', 'hint': bill.get('rechCustHint') or ''})
        fav = await _post(session, st, '/api/commonUserMobileService/commonUserRechargeList',
                          {'merchantId': st['merchant_id'], 'userInfoId': st['user_info_id'], 'rechChargeTypeId': '371'},
                          ORIGIN + '/SL321200?ssoType=true')
        for entries in (fav.get('listUser') or {}).values() if isinstance(fav.get('listUser'), dict) else []:
            for e in entries if isinstance(entries, list) else []:
                room = normalize_room(e.get('custRechNo') or e.get('rechNo') or '')
                if room and room not in st['favorites']:
                    st['favorites'].append(room)
    except (campus.CampusError, ValueError, TypeError):
        pass
    if not st['units']:
        st['units'] = [{'id': 375, 'name': '丰台校区', 'type': '丰台电费充值', 'hint': '楼号-楼层-房间号'}]
    st['at'] = time.monotonic()
    return st


def _unit(st: dict, campus_name: str) -> dict:
    want = campus_name or '丰台'
    unit = next((u for u in st['units'] if want in u['name'] or want in u['type']), None)
    if not unit:
        names = '、'.join(sorted({u['name'] or u['type'] for u in st['units']}))
        raise Unsupported(f'缴费平台目前只有{names}的电费项目，{want}校区请用学校官方渠道查询')
    return unit


async def query(session, user_id: str, room: str, campus_name: str) -> dict:
    """查一个宿舍的剩余电量。session 是 campus.Session。"""
    room = normalize_room(room)
    if not room:
        raise campus.CampusError('宿舍号格式应为 楼号-楼层-房间号，如 1-2-1203')
    st = _state.get(user_id)
    fresh = st and time.monotonic() - st['at'] < STATE_TTL
    for attempt in range(2):
        if not fresh or attempt:
            st = _state[user_id] = await _establish(session)
        unit = _unit(st, campus_name)
        try:
            res = await _post(session, st, '/api/rechargeMobileService/selectAndCheckOrder',
                              {'merchantId': st['merchant_id'], 'userInfoId': st['user_info_id'], 'rechMerMapId': unit['id'],
                               'custRechNo': room}, ORIGIN + '/SL321110?ssoType=true')
        except campus.CampusError:
            if attempt:
                raise
            continue
        if res.get('type') != 'S' and re.search(r'登录|过期|失效|session', str(res.get('message') or ''), re.I) and not attempt:
            continue  # 缴费平台会话过期：重新进入一次
        data = parse(res, room)
        return {**data, 'campus': data['campus'] or unit['name'], 'favorites': st.get('favorites', [])}
    raise campus.CampusError('缴费平台会话异常，请稍后再试')
