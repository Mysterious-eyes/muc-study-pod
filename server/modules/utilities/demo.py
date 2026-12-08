"""示例数据：没绑定校园账号时预览“生活舱”页面（参考 muc-campus-hub 的演示模式）。数值全部虚构。

示例经过与真实数据相同的解析函数，所以页面上看到的计算（免费额度剩余、流量包、电量分档、月度合计）和真实情况一致。
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from . import ecard, network, power


def build(variant: str = 'default') -> dict:
    now = datetime.now(timezone.utc)
    stamp = now.isoformat(timespec='seconds')
    packages = [{'package_name': '100元300G', 'bytes': '300 GB', 'used_bytes': '48.46 GB', 'remain_bytes': '251.54 GB',
                 'amount': '100', 'add_time': '2026-09-19'},
                {'package_name': '10元20G', 'bytes': '20 GB', 'used_bytes': '0 B', 'remain_bytes': '20 GB',
                 'amount': '10', 'add_time': '2026-11-30'}] if variant == 'packages' else []
    net = network.parse_json({'e': 0, 'd': {
        'accountInfo': {'balance': '12.50', 'user_available': '正常', 'user_status': '否'},
        'userInfo': {'role': {'identity': '研究生'}},
        'data': [{'products_name': '丰台校区学生', 'billing_name': '免费策略---免费70GB---1GB1元（超出70GB）---校内流量',
                  'checkout_date': '2027-01-01', 'sum_bytes': '35.45 GB', 'sum_seconds': '186.12 Hrs', 'sum_times': 81,
                  'user_balance': '0 元', 'user_charge': '0 元', 'package': packages}]}})
    pw = power.parse({'type': 'S', 'datajson': {'custRechNo': '1-2-1203', 'rechUnitName': '丰台校区', 'deviceInfo': [
        {'nameValue': '丰台校区1号楼1203', 'infos': [{'key': 'RemainEnergy', 'keyName': '当前剩余(度)', 'keyValue': '42.6'}]}]}},
        '1-2-1203')
    today = date.today()
    rows = [{'txamt': '-12.50', 'txdate': f'{today:%Y-%m-%d} 12:03:11', 'mername': '丰台校区一食堂', 'summary': '消费'},
            {'txamt': '-3.00', 'txdate': f'{today:%Y-%m-%d} 07:41:52', 'mername': '丰台校区二食堂', 'summary': '消费'},
            {'txamt': '100.00', 'txdate': f'{today.replace(day=1):%Y-%m-%d} 18:20:05', 'mername': '圈存', 'summary': '充值'},
            {'txamt': '-6.80', 'txdate': f'{today - timedelta(days=1) if today.day > 1 else today:%Y-%m-%d} 18:12:40',
             'mername': '超市', 'summary': '消费'}]
    card = {'balance': 88.4, 'month': {'from': today.replace(day=1).isoformat(), 'to': today.isoformat(), **ecard.summarize(rows)}}
    readings = [{'id': 'd1', 'kwh': 58.0, 'at': (now - timedelta(days=4)).isoformat(timespec='seconds'), 'source': 'auto'},
                {'id': 'd2', 'kwh': 42.6, 'at': stamp, 'source': 'auto'}]
    return {
        'demo': True, 'linked': True, 'status': 'ok', 'urls': {'network': network.NETWORK_URL, 'power': power.CAS_ENTRY, 'ecard': ecard.ENTRY},
        'network': {'data': {**net, 'updated': stamp}, 'stale': False, 'error': ''},
        'power': {'data': {**pw, 'campus': '丰台校区', 'favorites': ['1-2-1203'], 'updated': stamp}, 'stale': False, 'error': '',
                  'dorm': {'campus': '丰台', 'room': '1-2-1203', 'threshold': 20}, 'last': readings[1], 'readings': readings[::-1],
                  'estimate': {'daily': 3.9, 'days_left': 10.9, 'based_on': [readings[0]['at'][:10], readings[1]['at'][:10]]},
                  'low': False, 'auto': True, 'steps': []},
        'ecard': {'data': {**card, 'updated': stamp}, 'stale': False, 'error': ''},
    }
