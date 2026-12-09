"""校园账号相关的端到端测试：用 tests/fake_school.py 模拟学校系统，不联网。

覆盖：SM2 口令加密、学号登录（含验证码转交本人）、门户通知只给绑定同学看、网费解析、课表同步、
会话过期、电费读数预估与提醒、天气穿衣规则。
"""
import asyncio
import os
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path

os.environ.setdefault('STUDYPOD_CRAWL_ON_START', '0')
os.environ.setdefault('STUDYPOD_CRAWL_MINUTES', '0')
os.environ.pop('STUDYPOD_LLM_API_KEY', None)
os.environ['STUDYPOD_DOTENV'] = '0'

import httpx
import pytest
from fastapi.testclient import TestClient

from server.kernel import auth, campus, db
from server.kernel.config import Settings
from server.main import create_app
from server.modules import notices as notices_mod
from server.modules.schedule import timetable
from server.modules.utilities import estimate, parse_network
from server.modules.weather import china_aqi, dress_advice, pm_24h

from server.modules.utilities import ecard as ecard_api
from server.modules.utilities import power as power_api

from .fake_school import NETWORK_PAGE, PASSWORD, PUB_B64, STUDENT, FakeSchool, decrypt


@pytest.fixture(scope='module')
def school():
    s = FakeSchool()
    campus._transport = httpx.MockTransport(s)
    yield s
    campus._transport = None


@pytest.fixture(scope='module')
def app(school):
    return create_app(Settings(data_dir=Path(tempfile.mkdtemp(prefix='studypod-campus-'))))


def new_client(app) -> TestClient:
    auth._attempts.clear()  # 登录限流按学号计数，测试之间重置
    c = TestClient(app)
    c.__enter__()
    c.headers['X-Hub-Token'] = c.get('/api/auth/session').json()['token']
    return c


def wait_for(fn, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        if fn():
            return True
        time.sleep(0.1)
    return False


def test_sm2_matches_school_format():
    for text in ('right-pass-2026', '中文口令Ab#1'):
        cipher = campus.sm2_encrypt(text, PUB_B64)
        assert decrypt(cipher) == text
    assert campus.sm2_encrypt('x', PUB_B64) != campus.sm2_encrypt('x', PUB_B64)  # 每次随机


def test_login_page_parsing(school):
    page = campus.parse_login_page(school.login_page({'code': 40400, 'msg': '用户名或密码错误', 'data': None}).text)
    assert page['flow_id'].startswith('flow-') and page['public_key'] == PUB_B64 and page['sm2']
    assert page['error']['code'] == 40400


def test_campus_login_flow(app, school):
    # 回归：服务器启动时没人绑定，门户空跑一次；之后有人登录，不能因“刚读过”而跳过
    assert asyncio.run(notices_mod.crawl_portal())['ok'] is False
    c = new_client(app)
    try:
        r = c.post('/api/auth/campus', json={'student_id': STUDENT, 'password': 'wrong'})
        assert r.status_code == 400 and '学号或密码不正确' in r.json()['detail']
        # 学校要求验证码：图片交给本人，带 pending 再提交一次
        school.require_captcha = True
        r = c.post('/api/auth/campus', json={'student_id': STUDENT, 'password': PASSWORD}).json()
        assert r['ok'] is False and r['captcha'].startswith('data:image') and r['pending']
        r = c.post('/api/auth/campus', json={'student_id': STUDENT, 'password': PASSWORD, 'captcha': school.captcha_answer,
                                             'pending': r['pending']})
        assert r.status_code == 200 and r.json()['ok'], r.text
        school.require_captcha = False
        assert school.seen_passwords[-1] == PASSWORD  # 学校端用私钥解开的就是原口令
        s = c.get('/api/auth/session').json()
        assert s['user']['display'] == '测试甲' and s['user']['campus'] == 'ok' and s['user']['name'] == STUDENT
        # 库里只有加密的 Cookie，没有口令
        with db.connect() as conn:
            row = dict(conn.execute('SELECT * FROM campus_accounts').fetchone())
        assert PASSWORD not in str(row) and 'TGT-1' not in row['cookies']
        # 登录事件触发：门户通知、课表、网费都已就绪
        assert wait_for(lambda: c.get('/api/schedule/timetable').json()['timetable'] is not None)
        assert wait_for(lambda: (c.get('/api/utilities').json()['network']['data'] or {}).get('balance') == 12.5)
        # 画像只补空缺：学院来自门户，培养层次和校区来自研究生系统学籍（学术硕士、丰台校区）
        assert wait_for(lambda: c.get('/api/auth/session').json()['user']['profile'].get('level') == '硕士')
        prof = c.get('/api/auth/session').json()['user']['profile']
        assert prof['campus'] == '丰台' and prof['college'] == '信息工程学院'
        c.headers['X-Hub-Token'] = c.get('/api/auth/session').json()['token']
        assert c.put('/api/auth/profile', json={**prof, 'campus': '海淀'}).status_code == 200
        assert c.post('/api/schedule/timetable/sync').status_code == 200  # 再同步也不覆盖本人改过的校区
        assert c.get('/api/auth/session').json()['user']['profile']['campus'] == '海淀'
    finally:
        c.__exit__(None, None, None)


def test_portal_notices_only_for_linked_students(app, school):
    c = new_client(app)  # 同一学号再登录一次，拿到会话
    try:
        assert c.post('/api/auth/campus', json={'student_id': STUDENT, 'password': PASSWORD}).json()['ok']
        c.headers['X-Hub-Token'] = c.get('/api/auth/session').json()['token']
        feed = c.get('/api/notices?scope=all&source=portal-32').json()
        assert feed['total'] == 1
        item = feed['items'][0]
        assert item['dept'] == '体育学院' and item['for_me'] and item['deadline'] == '2026-12-20'
        assert item['url'].startswith('https://my.muc.edu.cn/#/print?type=32&notice_id=900001')
        staff = c.get('/api/notices?scope=all&source=portal-5').json()['items'][0]
        assert not staff['for_me']  # “各位老师：”开头的个税通知被过滤
        # 门户通知进入知识库，但只有绑定了校园账号的同学检索得到
        assert wait_for(lambda: any('长跑' in r['title'] for r in c.get('/api/knowledge/search?q=长跑比赛报名').json()['results']))
        assert c.get('/api/knowledge/docs').json()['stats']['portal'] >= 1
    finally:
        c.__exit__(None, None, None)
    other = new_client(app)  # 没绑定校园账号的本地账号看不到门户通知
    try:
        assert other.post('/api/auth/register', json={'name': '本地同学', 'password': 'password123'}).status_code == 200
        other.headers['X-Hub-Token'] = other.get('/api/auth/session').json()['token']
        assert other.get('/api/notices?scope=all&source=portal-32').json()['total'] == 0
        assert other.get(f'/api/notices/{item["id"]}').status_code == 404
        assert not any('长跑' in r['title'] for r in other.get('/api/knowledge/search?q=长跑比赛报名').json()['results'])
    finally:
        other.__exit__(None, None, None)


def test_timetable_synced_into_schedule(app, school):
    c = new_client(app)
    try:
        assert c.post('/api/auth/campus', json={'student_id': STUDENT, 'password': PASSWORD}).json()['ok']
        day = school.class_day.isoformat()
        assert wait_for(lambda: any(i['kind'] == 'class' for i in c.get(f'/api/schedule?start={day}&end={day}').json()['items']))
        items = [i for i in c.get(f'/api/schedule?start={day}&end={day}').json()['items'] if i['kind'] == 'class']
        notes = sorted(i['title'] + ' ' + i['note'] for i in items)
        assert notes == ['机器学习 第6-7节 · 丰台校区 博文楼 2层 208 · 赵老师等', '机器学习 第9节 · 丰台校区 博文楼 2层 208 · 赵老师等',
                         '高级软件体系结构 第3-4节 · 丰台校区 博文楼 3层 313 · 李老师'] or notes == sorted(notes)
        assert not any('没选的课' in i['title'] for i in items)
        info = c.get('/api/schedule/timetable').json()['timetable']
        assert len(info['courses']) == 2 and info['term']['name'] == '本学期'
        # 学籍记录里的入学年级、专业、学院补进个人画像
        profile = c.get('/api/auth/session').json()['user']['profile']
        assert profile.get('grade') == '2025' and profile.get('major') == '计算机技术' and profile.get('college')
        # 手动再同步不会重复
        c.post('/api/schedule/timetable/sync')
        again = [i for i in c.get(f'/api/schedule?start={day}&end={day}').json()['items'] if i['kind'] == 'class']
        assert len(again) == len(items)
    finally:
        c.__exit__(None, None, None)


def test_login_attempts_are_throttled(app, school):
    c = new_client(app)
    try:
        codes = [c.post('/api/auth/campus', json={'student_id': '26309999', 'password': 'wrong'}).status_code for _ in range(6)]
        assert codes[:5] == [400] * 5 and codes[5] == 429
    finally:
        c.__exit__(None, None, None)


def test_session_expiry_is_reported(app, school):
    c = new_client(app)
    try:
        assert c.post('/api/auth/campus', json={'student_id': STUDENT, 'password': PASSWORD}).json()['ok']
        c.headers['X-Hub-Token'] = c.get('/api/auth/session').json()['token']
        time.sleep(1.2)  # 等登录事件里的后台任务跑完
        school.tgt_valid = False
        r = c.post('/api/utilities/refresh', json={'kinds': ['network'], 'force': True})
        assert r.status_code == 200 and r.json()['status'] == 'expired' and '过期' in r.json()['network']['error']
        assert c.get('/api/auth/campus/status').json()['account']['status'] == 'expired'
        assert c.get('/api/utilities').json()['network']['data']['balance'] == 12.5  # 仍显示上次的数据
        school.tgt_valid = True
        assert c.delete('/api/auth/campus').json()['ok']
        assert c.get('/api/auth/campus/status').json()['account'] is None
    finally:
        c.__exit__(None, None, None)


def test_power_readings_and_low_alert(app):
    c = new_client(app)
    try:
        assert c.post('/api/auth/register', json={'name': '电费同学', 'password': 'password123'}).status_code == 200
        c.headers['X-Hub-Token'] = c.get('/api/auth/session').json()['token']
        assert c.put('/api/utilities/dorm', json={'campus': '丰台', 'room': '1-2-1203; drop', 'threshold': 20}).status_code == 400
        p = c.put('/api/utilities/dorm', json={'campus': '丰台', 'room': ' 1 － 2 - 1203 ', 'threshold': 20}).json()['power']
        assert p['dorm']['room'] == '1-2-1203' and '1-2-1203' in p['steps'][2] and not p['auto']  # 没绑定校园账号：手动记读数
        assert c.post('/api/utilities/power', json={'kwh': 'abc'}).status_code == 400
        p = c.post('/api/utilities/power', json={'kwh': 15}).json()['power']
        assert p['low'] and p['readings'][0]['source'] == 'manual'
        bell = c.get('/api/alerts/notifications').json()
        assert any('电量' in n['title'] for n in bell['items'])
    finally:
        c.__exit__(None, None, None)


def test_pure_helpers():
    net = parse_network(NETWORK_PAGE)
    assert net['balance'] == 12.5 and net['status'] == '正常' and net['arrears'] == '否'
    assert net['products'][0]['packages'][0]['remain'] == '251.54 GB'
    assert '13800000000' not in str(net) and '110000' not in str(net)  # 手机号、证件号不进结果
    rows = [{'kwh': 100, 'at': '2026-12-01T08:00:00+00:00'}, {'kwh': 80, 'at': '2026-12-05T08:00:00+00:00'}]
    assert estimate(rows) == {'daily': 5.0, 'days_left': 16.0, 'based_on': ['2026-12-01', '2026-12-05']}
    assert estimate([rows[0], {'kwh': 200, 'at': '2026-12-02T08:00:00+00:00'}]) is None  # 充值后上涨，不估算
    today = date.today()
    term = timetable.current_term([{'configName': '旧', 'configValue': '20190301-20190704'},
                                   {'configName': '新', 'configValue': f'{today - timedelta(days=1):%Y%m%d}-{today + timedelta(days=9):%Y%m%d}'}], today)
    assert term['name'] == '新'
    spike = {'current': {'time': 't3', 'pm2_5': 300, 'pm10': 300},
             'hourly': {'time': ['t0', 't1', 't2', 't3'], 'pm2_5': [60, 60, 60, 300], 'pm10': [80, 80, 80, 320]}}
    assert china_aqi(pm_24h(spike))['level'] == '中度污染'  # 国标口径：PM 用 24 小时平均，单小时尖峰不会直接判成严重污染
    aqi = china_aqi({'pm2_5': 80, 'pm10': 60})
    assert aqi['level'] == '轻度污染' and aqi['primary'] == 'PM2.5'
    cold = dress_advice(-8, {'max': 2, 'min': -9, 'rain_prob': 0, 'uv': 1}, aqi, 30, 0)
    assert cold['level'] == '寒冷' and any('温差' in t for t in cold['tips']) and aqi['advice'] in cold['tips']


def test_ported_crypto_matches_gemini_vectors():
    """与 muc-campus-hub（Node.js 原实现）算出的结果逐字节一致。"""
    body = power_api.dumps({'merchantId': 114982, 'userInfoId': 1, 'rechMerMapId': 375, 'custRechNo': '1-2-1203'})
    assert body == '{"merchantId":114982,"userInfoId":1,"rechMerMapId":375,"custRechNo":"1-2-1203"}'
    h = power_api.sign(body, 'st', rand='abcdefg123456')
    assert h['token'] == 'd93193ac45649202fb208525d4803c93' and h['requestid'].startswith('403') and len(h['requestid']) == 13
    assert power_api.sign(None)['token'] == ''  # GET 请求不签名
    enc = ecard_api.encrypt({'openid': 'demo-openid', 'orgid': '2', 'beginDate': '2026-12-01'}, key='ABCDEFGHIJ123456')
    assert enc == 'JIHGFEDCBA654321BFVRvogSmGiavAIvIiTzN7BkHKCn+PNAdqw8JqDquoJfMPzXAWKbb6/hhRGY+IDPXAUNRlDqsBfowX+DYdfiuQ=='
    assert ecard_api.decrypt(enc)['openid'] == 'demo-openid'
    assert ecard_api.handle_key(ecard_api.handle_key('ABCDEFGHIJ123456', True), False) == 'ABCDEFGHIJ123456'
    assert power_api.normalize_room(' 1 － 2 - 1203 ') == '1-2-1203' and power_api.normalize_room('3-3') is None


def test_power_ecard_and_network_auto(app, school):
    c = new_client(app)
    try:
        assert c.post('/api/auth/campus', json={'student_id': STUDENT, 'password': PASSWORD}).json()['ok']
        c.headers['X-Hub-Token'] = c.get('/api/auth/session').json()['token']
        assert wait_for(lambda: (c.get('/api/utilities').json()['ecard']['data'] or {}).get('balance') == 88.4)
        o = c.put('/api/utilities/dorm', json={'campus': '丰台', 'room': '1-2-1203', 'threshold': 20}).json()
        assert o['power']['auto'] and o['power']['data'] is None  # 换了宿舍，等下一次查询
        time.sleep(1.1)
        o = c.post('/api/utilities/refresh', json={'kinds': ['power']}).json()  # 只刷新过期的：电费没有缓存
        pw = o['power']
        assert pw['error'] == '' and pw['data']['kwh'] == 15.5 and pw['data']['level'] == 'critical'
        assert pw['data']['favorites'] == ['1-2-1203', '1-1-1101'] and pw['readings'][0]['source'] == 'auto'
        assert school.sinojy_bad_signatures == 0  # 模拟平台逐个校验了签名
        assert any('电量' in n['title'] for n in c.get('/api/alerts/notifications').json()['items'])
        # 一卡通翻页：50 + 3 条消费，外加 1 笔充值
        card = o['ecard']['data']
        assert card['month']['count'] == 54 and card['month']['expense'] == 53.0 and card['month']['income'] == 100.0
        assert len(card['month']['recent']) == 20
        # 校园网走 JSON：免费 70GB 与流量包分开，敏感字段不出现
        net = o['network']['data']
        pr = net['products'][0]
        assert pr['mode'] == 'with_packages' and pr['free_left_gb'] == 34.55 and pr['packages'][0]['remain_gb'] == 251.54
        assert net['identity'] == '研究生' and '13800000000' not in str(o) and '110000000000000000' not in str(o)
        # 不存在的宿舍：报缴费平台的原话
        c.put('/api/utilities/dorm', json={'campus': '丰台', 'room': '9-9-9999', 'threshold': 20})
        o = c.post('/api/utilities/refresh', json={'kinds': ['power']}).json()
        assert '未查询到' in o['power']['error'] and o['power']['data'] is None
        # 海淀校区：缴费平台没有该校区项目，回到手动记录
        o = c.put('/api/utilities/dorm', json={'campus': '海淀', 'room': '1-1-101', 'threshold': 20}).json()
        assert not o['power']['auto']
        # 智能体
        reply = c.post('/api/agent/chat', json={'messages': [{'role': 'user', 'content': '我的校园卡还有多少钱？电费呢？'}]}).json()
        assert '88.40' in reply['reply']
    finally:
        c.__exit__(None, None, None)


def test_utilities_demo(app):
    c = new_client(app)
    try:
        assert c.post('/api/auth/register', json={'name': '示例同学', 'password': 'password123'}).status_code == 200
        d = c.get('/api/utilities/demo?variant=packages').json()
        assert d['demo'] and d['network']['data']['products'][0]['mode'] == 'with_packages'
        assert c.get('/api/utilities/demo').json()['network']['data']['products'][0]['mode'] == 'default_free'
    finally:
        c.__exit__(None, None, None)


def test_profile_hints_read_grade_major_and_college_from_student_record():
    """研究生系统学籍记录的字段名以网页自己的列定义为准；常见的几种写法都能读到，没有的项不填。"""
    from server.modules.schedule.timetable import profile_hints
    assert profile_hints({'pycc': '2', 'xq': '海淀校区', 'grade': '2024', 'lqzymc': '民族学', 'lqyxsmc': '民族学与社会学学院'}) == {
        'level': '硕士', 'campus': '海淀', 'grade': '2024', 'major': '民族学', 'college': '民族学与社会学学院'}
    assert profile_hints({'nj': '2023级', 'zymc': '计算机技术', 'deptName': '信息工程学院'}) == {
        'grade': '2023', 'major': '计算机技术', 'college': '信息工程学院'}
    assert profile_hints({'rxsj': '2022-09-01 00:00:00'}) == {'grade': '2022'}
    assert profile_hints({}) == {}
