"""平台端到端测试：不联网，用 tests/fixtures 里保存的学校网页。

    ~/.venvs/muc-study-pod/bin/python -m pytest -q tests
"""
import os
import tempfile
from pathlib import Path

os.environ['STUDYPOD_DATA'] = tempfile.mkdtemp(prefix='studypod-tests-')
os.environ['STUDYPOD_CRAWL_ON_START'] = '0'
os.environ['STUDYPOD_CRAWL_MINUTES'] = '0'
os.environ.pop('STUDYPOD_LLM_API_KEY', None)
os.environ['STUDYPOD_DOTENV'] = '0'

import pytest
from fastapi.testclient import TestClient

from server.main import create_app
from server.modules.notices import store
from server.modules.notices.classify import classify, find_times
from server.modules.notices.extract import extract_detail, extract_items
from server.modules.notices.sources import BY_ID

FIX = Path(__file__).parent / 'fixtures'


def load(name):
    return (FIX / name).read_text(encoding='utf-8', errors='replace')


def seed_from_fixtures():
    for fname, sid, url, marker in [('muc_tzgg.html', 'muc-tzgg', 'https://www.muc.edu.cn/tzgg.htm', None),
                                    ('jw_tzgg.html', 'jw-tzgg', 'https://jw.muc.edu.cn/tzgg.htm', None),
                                    ('career.html', 'career-tzgg', 'https://career.muc.edu.cn/', 'id="tabs-29"'),
                                    ('met_tzgg.html', 'met-tzgg', 'https://met.muc.edu.cn/tzgg1/tzgg.htm', None)]:
        for item in extract_items(load(fname), url, marker):
            item.update(source=sid, content='', attachments=[], detail=1)
            item.update(classify(item, BY_ID[sid]))
            item.update(find_times(item['title'] + item['summary'], item['published']))
            store.upsert(item)


@pytest.fixture(scope='module')
def client():
    app = create_app()
    with TestClient(app) as c:
        seed_from_fixtures()
        token = c.get('/api/auth/session').json()['token']
        r = c.post('/api/auth/register', json={'name': '测试同学', 'password': 'password123',
                                               'profile': {'level': '本科', 'grade': '2023', 'campus': '海淀'}},
                   headers={'X-Hub-Token': token})
        assert r.status_code == 200, r.text
        c.headers['X-Hub-Token'] = c.get('/api/auth/session').json()['token']
        yield c


def test_extractors_cover_each_template():
    assert len(extract_items(load('jw_tzgg.html'), 'https://jw.muc.edu.cn/tzgg.htm')) >= 10
    career = extract_items(load('career.html'), 'https://career.muc.edu.cn/', 'id="tabs-29"')
    assert career and all(i['published'] for i in career)
    met = extract_items(load('met_tzgg.html'), 'https://met.muc.edu.cn/tzgg1/tzgg.htm')
    assert met[0]['summary'].startswith('各位老师、各位同学')
    detail = extract_detail(load('muc_detail.html'), 'https://www.muc.edu.cn/info/1083/57068.htm')
    assert detail['published'] == '2026-12-03' and detail['attachments']


def test_staff_notices_are_filtered():
    src = BY_ID['muc-tzgg']
    assert classify({'title': '中央民族大学海淀校区燃气调压箱委托管理服务项目比选公告'}, src)['audience'] == 'staff'
    assert classify({'title': '关于面向在职教职工开通校园虚拟卡的通知', 'summary': '全体教职工：为持续推进'}, BY_ID['met-tzgg'])['audience'] == 'staff'
    c = classify({'title': '关于举办第五届“京彩大创”北京大学生创新创业大赛的通知'}, BY_ID['jw-tzgg'])
    assert c['audience'] == 'student' and '竞赛创新' in c['tags'] and c['base_score'] >= 80


def test_deadline_extraction():
    assert find_times('报名截止时间：12月20日17:00', '2026-12-05')['deadline'] == '2026-12-20'
    assert find_times('请于1月5日前提交材料', '2026-12-10')['deadline'] == '2027-01-05'
    t = find_times('讲座时间：12月12日 14:00', '2026-12-05')
    assert t == {'deadline': '', 'event_at': '2026-12-12'}


def test_auth_and_csrf(client):
    anon = TestClient(client.app)
    assert anon.get('/api/notices').status_code == 401
    assert client.post('/api/notices/refresh', headers={'X-Hub-Token': 'wrong'}).status_code == 403
    me = client.get('/api/auth/session').json()['user']
    assert me['admin'] and me['profile']['campus'] == '海淀'


def test_notice_feed_for_me(client):
    feed = client.get('/api/notices').json()
    assert feed['counts']['filtered'] > 0
    titles = [i['title'] for i in feed['items']]
    assert not any('比选' in t for t in titles)
    assert any('大创' in t or '选调' in t for t in titles)
    filtered = client.get('/api/notices?scope=filtered').json()['items']
    assert any('比选' in i['title'] for i in filtered)
    nid = feed['items'][0]['id']
    assert client.post(f'/api/notices/{nid}/state', json={'starred': True}).json()['starred']
    assert client.get('/api/notices?starred=true&scope=all').json()['total'] == 1
    assert client.get('/api/notices/calendar.ics').text.startswith('BEGIN:VCALENDAR')


def test_platform_manifest_and_papernest_embed(client):
    manifest = client.get('/api/platform').json()
    assert [m['id'] for m in manifest['modules']] == ['weather', 'notices', 'schedule', 'utilities', 'papers', 'agent', 'knowledge', 'alerts']
    boot = client.get('/api/papernest/bootstrap')
    assert boot.status_code == 200, boot.text
    assert boot.json()['token'] == client.headers['X-Hub-Token']
    assert 'zotero' not in boot.json()['features']
    # 未启用的功能返回 404；启用的正常
    assert client.post('/api/papernest/zotero/test').status_code == 404
    assert client.get('/api/papernest/study-boards').status_code == 200
    d = client.post('/api/papernest/directions', json={'name': '测试方向', 'description': '', 'keywords': ['rag'],
                                                      'excludes': [], 'categories': ['cs.CL']})
    assert d.status_code == 200, d.text
    # 另一个用户看不到我的研究方向
    other = TestClient(client.app)
    t = other.get('/api/auth/session').json()['token']
    other.post('/api/auth/register', json={'name': '另一位', 'password': 'password123'}, headers={'X-Hub-Token': t})
    assert other.get('/api/papernest/bootstrap').json()['directions'] == []


def test_agent_rules_mode(client):
    r = client.post('/api/agent/chat', json={'messages': [{'role': 'user', 'content': '最近有什么比赛吗？'}]}).json()
    assert r['mode'] == 'rules' and r['steps'][0]['tool'] == 'search_notices'
    assert '大创' in r['reply']
    r = client.post('/api/agent/chat', json={'messages': [{'role': 'user', 'content': '学校官网入口在哪'}]}).json()
    assert 'jw.muc.edu.cn' in r['reply']
    b = client.get('/api/agent/brief').json()
    assert '测试同学' in b['text']


def test_score_explanation_sums_to_score(client):
    for n in client.get('/api/notices?scope=all&limit=100').json()['items']:
        assert 50 + sum(r['delta'] for r in n['reasons']) == n['score'], n['title']



def _future(days):
    from datetime import date, timedelta
    return (date.today() + timedelta(days=days)).isoformat()


def test_event_driven_alerts_and_knowledge(client):
    """抓到新通知 → notices.new 事件 → 订阅推送写站内通知、知识库建索引（两个模块互不知道对方）。"""
    import asyncio
    item = {'title': '关于2026-2027学年国家奖学金评审工作的通知', 'url': 'https://jw.muc.edu.cn/info/9999/1.htm',
            'published': _future(0), 'summary': '各位同学：国家奖学金申请条件为学年综合测评排名前10%，且无不及格科目。',
            'content': '各位同学：国家奖学金申请条件为学年综合测评排名前10%，且无不及格科目。请于' + _future(5)[5:7].lstrip('0') + '月'
                       + _future(5)[8:].lstrip('0') + '日前向学院提交申请表。', 'source': 'jw-tzgg', 'attachments': [], 'detail': 1, 'pinned': False}
    item.update(classify(item, BY_ID['jw-tzgg']))
    item.update(find_times(item['title'] + item['content'], item['published']))
    assert item['deadline'] == _future(5)
    store.upsert(item)
    kernel = client.app.state.kernel
    asyncio.run(kernel.bus.publish('notices.new', {'notices': store.public_rows([store.nid(item['url'])])}))
    n = client.get('/api/alerts/notifications').json()
    assert n['unread'] >= 1 and '国家奖学金' in n['items'][0]['body']
    client.post('/api/alerts/notifications/read', json={})
    assert client.get('/api/alerts/notifications').json()['unread'] == 0
    hits = client.get('/api/knowledge/search', params={'q': '国家奖学金申请条件'}).json()['results']
    assert hits and '综合测评' in hits[0]['text']
    r = client.post('/api/agent/chat', json={'messages': [{'role': 'user', 'content': '国家奖学金申请条件是什么？'}]}).json()
    assert r['steps'][0]['tool'] == 'search_knowledge' and '综合测评' in r['reply']


def test_alert_rules_validation(client):
    bad = client.put('/api/alerts/rules', json={'wecom': 'https://evil.example.com/cgi-bin/webhook/send?key=1'})
    assert bad.status_code == 400
    ok = client.put('/api/alerts/rules', json={'tags': ['竞赛创新'], 'keywords': ['保研'], 'min_score': 60}).json()['rule']
    assert ok['tags'] == ['竞赛创新'] and ok['enabled']
    from server.modules.alerts import matches
    assert matches(ok, {'title': '关于2027年推免保研的通知', 'tags': ['升学深造'], 'base_score': 40, 'audience': 'student'})
    assert not matches(ok, {'title': '讲座', 'tags': ['讲座活动'], 'base_score': 90, 'audience': 'student'})
    assert not matches(ok, {'title': '保研比选', 'tags': [], 'base_score': 90, 'audience': 'staff'})


def test_schedule_only_has_chosen_notices(client):
    todo = client.post('/api/schedule', json={'title': '交软件体系结构报告', 'due': _future(3), 'kind': 'homework'}).json()
    items = client.get('/api/schedule').json()['items']
    assert '交软件体系结构报告' in [i['title'] for i in items]
    assert not any(i['kind'] in ('notice', 'event') for i in items)  # 通知的截止日期不再自动进日程
    dl = client.get('/api/notices/deadlines?days=120').json()
    nid = next(d['id'] for d in dl if '国家奖学金' in d['title'])
    r = client.post('/api/schedule/from-notice', json={'notice_id': nid}).json()  # 点“加入日程”
    assert r['added'] and r['added'][0]['kind'] == 'notice'
    assert client.post('/api/schedule/from-notice', json={'notice_id': nid}).json()['added'] == []  # 不重复加
    assert nid in client.get('/api/schedule/notices').json()['ids']
    assert any(i['notice_id'] == nid for i in client.get('/api/schedule').json()['items'])
    plain = next(n['id'] for n in client.get('/api/notices?scope=all&limit=100').json()['items'] if not n['deadline'] and not n['event_at'])
    assert client.post('/api/schedule/from-notice', json={'notice_id': plain}).status_code == 400  # 没识别到时间
    assert client.delete(f'/api/schedule/from-notice/{nid}').json()['removed'] >= 1
    assert nid not in client.get('/api/schedule/notices').json()['ids']
    assert 'BEGIN:VEVENT' in client.get('/api/schedule/calendar.ics').text
    assert client.patch(f'/api/schedule/{todo["id"]}', json={'done': True}).json()['done'] == 1
    r = client.post('/api/agent/chat', json={'messages': [{'role': 'user', 'content': '提醒我明天下午3点组会'}]}).json()
    assert r['steps'][0]['tool'] == 'add_schedule_item' and '15:00' in r['reply']
    other = TestClient(client.app)
    t = other.get('/api/auth/session').json()['token']
    other.post('/api/auth/register', json={'name': '第三位', 'password': 'password123'}, headers={'X-Hub-Token': t})
    assert other.get('/api/schedule').json()['items'] == []


def test_llm_review_adjusts_uncertain_notices(client):
    """规则拿不准的通知交给大模型复核：修正量 = (模型分 − 规则分) × 0.6，最多 ±25，作为一条单独的明细。"""
    import asyncio
    from server.modules.notices import review

    class FakeLLM:
        available, model = True, 'fake-model'

        async def chat(self, messages, tools=None, max_tokens=900, temperature=0.3):
            prompt = messages[-1]['content']
            items = []
            for i, block in enumerate(prompt.split('\n\n'), 1):
                value = 85 if '讲座' in block or '讲堂' in block else 10
                items.append({'i': i, 'value': value, 'audience': 'student' if value > 50 else 'staff', 'reason': '学术讲座' if value > 50 else '行政事务'})
            return {'content': '```json\n' + __import__('json').dumps({'items': items}, ensure_ascii=False) + '\n```'}

    lecture = {'title': '讲座预告 | 文华讲堂·民族学海外学者系列讲座第五期', 'url': 'https://example.muc.edu.cn/l1', 'published': _future(-1),
               'summary': '', 'content': '', 'attachments': [], 'pinned': 0, 'detail': 1, 'source': 'portal-8', 'restricted': 0}
    staff = {'title': '关于开展优秀教学管理奖评选工作的通知', 'url': 'https://example.muc.edu.cn/l2', 'published': _future(-1),
             'summary': '各学院：', 'content': '各学院：请组织申报。', 'attachments': [], 'pinned': 0, 'detail': 1, 'source': 'portal-6', 'restricted': 0}
    for it in (lecture, staff):
        it.update(classify(it, BY_ID[it['source']]))
        it.update(find_times(it['title'], it['published']))
        store.upsert(it)
    assert BY_ID['portal-8'] and store.query  # 规则先打分：讲座现在已能过线，课酬/教学管理被识别为教职工事务
    before = {n['url']: n for n in client.get('/api/notices?scope=all&limit=200').json()['items']}
    assert before[lecture['url']]['score'] >= 55
    res = asyncio.run(review.run(FakeLLM()))
    assert res['reviewed'] >= 1
    after = {n['url']: n for n in client.get('/api/notices?scope=all&limit=200').json()['items']}
    lec = after[lecture['url']]
    llm_row = next(r for r in lec['reasons'] if r['kind'] == 'llm')
    assert '学术讲座' in llm_row['text'] and 0 < llm_row['delta'] <= 25
    assert lec['for_me'] and lec['score'] > before[lecture['url']]['score']
    total = 50 + sum(r['delta'] for r in lec['reasons'])
    assert total == lec['score'] or lec['score'] == 100  # 明细之和仍等于展示分
    meta = client.get('/api/notices/meta').json()['review']
    assert meta['reviewed'] >= 1 and meta['weight'] == 0.6
    assert review.adjustment(52, 85) == 20 and review.adjustment(56, 10) == -25 and review.adjustment(50, None) == 0
    assert review.parse('好的：{"items":[{"i":1,"value":"70","audience":"x","reason":"r"},{"i":9,"value":5}]}', 2) == {1: {'value': 70, 'audience': 'mixed', 'reason': 'r'}}


def test_knowledge_upload_is_admin_only(client):
    r = client.post('/api/knowledge/docs', files={'file': ('学生手册节选.txt', '第十二条 学生因病不能参加期末考试的，应在考前申请缓考，并提交校医院证明。'.encode())})
    assert r.status_code == 200, r.text
    assert '缓考' in client.get('/api/knowledge/search', params={'q': '生病了怎么申请缓考'}).json()['results'][0]['text']
    other = TestClient(client.app)
    t = other.get('/api/auth/session').json()['token']
    other.post('/api/auth/register', json={'name': '普通同学', 'password': 'password123'}, headers={'X-Hub-Token': t})
    other.headers['X-Hub-Token'] = other.get('/api/auth/session').json()['token']
    assert other.post('/api/knowledge/docs', files={'file': ('x.txt', '内容'.encode() * 20)}).status_code == 403


def test_miniprogram_token_session(client):
    """小程序不带 Cookie：登录时带 X-Client: miniprogram 拿会话令牌，之后用 Bearer；网页登录不返回令牌。"""
    mp = TestClient(client.app)
    public = mp.get('/api/auth/session').json()['token']
    r = mp.post('/api/auth/register', json={'name': '小程序同学', 'password': 'password123'},
                headers={'X-Hub-Token': public, 'X-Client': 'miniprogram'}).json()
    assert r['ok'] and len(r['session']) > 20
    mp.cookies.clear()  # 小程序没有 Cookie
    auth = {'Authorization': 'Bearer ' + r['session']}
    s = mp.get('/api/auth/session', headers=auth).json()
    assert s['user']['name'] == '小程序同学'
    assert mp.get('/api/notices?limit=1', headers=auth).status_code == 200
    assert mp.post('/api/schedule', json={'title': '小程序待办', 'due': _future(2)}, headers=auth).status_code == 403  # 没带 CSRF
    ok = mp.post('/api/schedule', json={'title': '小程序待办', 'due': _future(2)}, headers={**auth, 'X-Hub-Token': s['token']})
    assert ok.status_code == 200
    assert mp.get('/api/auth/session', headers={'Authorization': 'Bearer wrong'}).json()['user'] is None
    item = ok.json()
    done = mp.post('/api/schedule/' + item['id'], json={'done': True},  # wx.request 没有 PATCH，用 POST 加改写头
                   headers={**auth, 'X-Hub-Token': s['token'], 'X-HTTP-Method-Override': 'PATCH'})
    assert done.status_code == 200, done.text
    assert mp.post('/api/schedule/' + item['id'], json={'done': False},
                   headers={**auth, 'X-HTTP-Method-Override': 'PATCH'}).status_code == 403  # 改写后仍要 CSRF
    web = TestClient(client.app)
    t = web.get('/api/auth/session').json()['token']
    assert 'session' not in web.post('/api/auth/login', json={'name': '小程序同学', 'password': 'password123'}, headers={'X-Hub-Token': t}).json()
    assert mp.post('/api/auth/logout', headers={**auth, 'X-Hub-Token': s['token']}).json()['ok']
    assert mp.get('/api/auth/session', headers=auth).json()['user'] is None  # 退出后令牌作废


def _other_user(app, name):
    other = TestClient(app)
    t = other.get('/api/auth/session').json()['token']
    other.post('/api/auth/register', json={'name': name, 'password': 'password123'}, headers={'X-Hub-Token': t})
    other.headers['X-Hub-Token'] = other.get('/api/auth/session').json()['token']
    return other


def test_admin_platform_llm_and_paper_module_override(client, monkeypatch):
    """管理员在后台填平台大模型，立即生效；论文模块默认跟着平台走，单独配了自己的接口就用自己的，清除后回到平台。"""
    from backend import ai  # PaperNest
    from server.kernel import db as platform_db
    monkeypatch.setattr(ai, 'public_url', lambda url, allow_local=False: url)  # 测试不联网，不做域名解析
    assert _other_user(client.app, '普通同学乙').get('/api/admin/llm').status_code == 403

    view = client.get('/api/admin/llm').json()
    assert not view['available'] and view['source'] == 'none'
    assert client.put('/api/admin/llm', json={'base_url': 'ftp://x', 'model': 'm', 'api_key': 'k'}).status_code == 400
    view = client.put('/api/admin/llm', json={'base_url': 'https://llm.example.com/v1/', 'model': 'demo-chat',
                                              'api_key': 'sk-platform-123456789'}).json()
    assert view['available'] and view['source'] == 'admin' and view['key_hint'] == '…6789'
    assert view['base_url'] == 'https://llm.example.com/v1'
    with platform_db.connect() as c:  # 密钥加密保存
        assert 'sk-platform' not in c.execute("SELECT value FROM platform_settings WHERE key='llm'").fetchone()[0]
    platform = client.get('/api/platform').json()['llm']
    assert platform == {'available': True, 'model': 'demo-chat', 'source': 'admin'}
    # 不换地址可以不重填密钥；换了地址必须重填
    assert client.put('/api/admin/llm', json={'base_url': 'https://llm.example.com/v1', 'model': 'demo-pro'}).json()['has_key']
    assert client.put('/api/admin/llm', json={'base_url': 'https://other.example.com/v1', 'model': 'x'}).status_code == 400

    # 论文模块：默认用平台模型
    s = client.get('/api/papernest/settings').json()
    assert s['host_llm']['available'] and s['host_llm']['model'] == 'demo-pro'
    assert s['in_use']['id'] == 'host' and not s['in_use']['own']
    # 单独配置自己的接口：保存后论文模块改用它
    assert client.put('/api/papernest/providers/deepseek', json={'api_key': 'sk-own-abcdefgh', 'model': 'deepseek-chat'}).status_code == 200
    s = client.get('/api/papernest/settings').json()
    assert s['in_use'] == {'id': 'deepseek', 'name': 'DeepSeek', 'model': 'deepseek-chat', 'own': True, 'ready': True}
    # 清除密钥：回到平台模型
    client.put('/api/papernest/providers/deepseek', json={'clear_key': True})
    assert client.get('/api/papernest/settings').json()['in_use']['id'] == 'host'
    # 选了一个没填密钥的服务商，也回落到平台模型，不会报“请填写密钥”
    client.put('/api/papernest/settings', json={'active_provider': 'kimi'})
    assert client.get('/api/papernest/settings').json()['in_use']['id'] == 'host'
    assert ai.task_provider('translate')['id'] == 'host'
    client.put('/api/papernest/settings', json={'active_provider': 'host'})

    # 恢复 .env（测试里没配），论文模块同步变为不可用
    view = client.delete('/api/admin/llm').json()
    assert not view['available'] and view['source'] == 'none'
    assert not client.get('/api/papernest/settings').json()['host_llm']['available']


def test_admin_paper_storage_backup_export_and_clear(client):
    import io
    import zipfile
    client.get('/api/papernest/bootstrap')
    other = _other_user(client.app, '普通同学丙')
    assert other.get('/api/papers/admin/storage').status_code == 403
    other.post('/api/papernest/directions', json={'name': '丙的方向', 'description': '', 'keywords': ['graph'], 'excludes': [], 'categories': []})

    data = client.get('/api/papers/admin/storage').json()
    rows = {u['name']: u for u in data['users']}
    mine, theirs = rows['测试同学'], rows['普通同学丙']
    assert mine['has_data'] and theirs['has_data'] and theirs['directions'] == 1 and data['total_bytes'] > 0
    assert 'title' not in theirs  # 只看数量，不读内容

    exported = client.get(f"/api/papers/admin/storage/{theirs['space']}/export")
    assert exported.status_code == 200
    assert 'papernest.sqlite3' in zipfile.ZipFile(io.BytesIO(exported.content)).namelist()
    assert client.get('/api/papers/admin/storage/h-../export').status_code == 404  # 只认 h-<字母数字>，防止拼出别的路径
    assert client.get('/api/papers/admin/backups/secret.key').status_code == 404

    backup = client.post('/api/papers/admin/backups').json()
    assert backup['spaces'] >= 2 and backup['backups'][0]['name'] == backup['name']
    names = zipfile.ZipFile(io.BytesIO(client.get('/api/papers/admin/backups/' + backup['name']).content)).namelist()
    assert f"{theirs['space']}/papernest.sqlite3" in names
    assert client.delete('/api/papers/admin/backups/' + backup['name']).json()['backups'] == []

    assert client.delete(f"/api/papers/admin/storage/{theirs['space']}").json()['removed']
    rows = {u['name']: u for u in client.get('/api/papers/admin/storage').json()['users']}
    assert not rows['普通同学丙']['has_data']
    assert other.get('/api/papernest/bootstrap').json()['directions'] == []  # 再打开论文页得到一个空的新空间
