"""初始化本地演示数据：两个本地账号 + 学校公开网站的通知快照 + 几条示例日程。

    python scripts/init_local.py                 # 写入 STUDYPOD_DATA（默认 ./data）
    python scripts/init_local.py --export-notices # 开发用：把当前库里的公开通知导出成 demo/notices.json

可以重复运行：已经存在的账号、通知和日程不会重复写入，也不会改动已有数据。
账号只用于本机演示，部署到公网前请删掉或改密码。
"""
from __future__ import annotations

import json
import re
import secrets
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from server.kernel import auth, campus, db  # noqa: E402
from server.kernel.config import Settings  # noqa: E402
from server.modules import alerts, schedule  # noqa: E402
from server.modules.notices import review, store  # noqa: E402
from server.modules.notices.classify import classify, find_times  # noqa: E402
from server.modules.notices.sources import BY_ID, SOURCES  # noqa: E402

SEED = ROOT / 'demo' / 'notices.json'
ACCOUNTS = [
    dict(name='teacher', password='Teacher2026', display='演示管理员', admin=1,
         profile={'level': '硕士', 'grade': '2026', 'campus': '海淀', 'interests': ['软件', '人工智能']}),
    dict(name='student', password='Student2026', display='演示同学', admin=0,
         profile={'level': '硕士', 'grade': '2026', 'campus': '丰台', 'interests': ['讲座', '竞赛', '民族学']}),
]
TODOS = [  # （几天后，时间，类型，标题）——相对今天生成，什么时候运行都有未来日程可看
    (1, '14:00', 'todo', '小组讨论：体系结构设计评审'),
    (3, '', 'homework', '提交《高级软件体系结构》课程作业'),
    (5, '', 'paper', '精读一篇经典必读论文'),
    (8, '09:00', 'exam', '期末考试（示例）'),
]
# 公开通知正文里偶尔带有联系人电话、名单等信息，快照里一律遮掉或不收
PHONE = re.compile(r'(?<!\d)(?:1[3-9]\d{9}|(?:0\d{2,3}[- ]?)?\d{8})(?!\d)')
MAIL = re.compile(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+')
LISTS = re.compile(r'(名单|公示|录取|中选|中标|拟录|获奖|拟引进|拟推荐|聘任|任免)')


def add_accounts() -> list[str]:
    created = []
    with db.connect() as c:
        for a in ACCOUNTS:
            if c.execute('SELECT 1 FROM users WHERE name=?', (a['name'],)).fetchone():
                continue
            c.execute('INSERT INTO users(id, name, pw, admin, profile, created, display) VALUES(?,?,?,?,?,?,?)',
                      (secrets.token_hex(8), a['name'], auth._hash(a['password']), a['admin'],
                       json.dumps(auth.clean_profile(a['profile']), ensure_ascii=False), auth._now().isoformat(), a['display']))
            created.append(a['name'])
    return created


def add_notices() -> int:
    """通知快照只存原文，评分和截止日期在导入时由规则引擎现算，和线上抓取走同一套代码。"""
    added = 0
    for item in json.loads(SEED.read_text(encoding='utf-8')) if SEED.exists() else []:
        source = BY_ID.get(item['source'])
        if not source or source.get('restricted'):
            continue
        # detail=0 表示正文还没取：联网时下一轮抓取会自动补上
        item = {'summary': '', 'content': '', 'attachments': [], 'pinned': 0, **item, 'detail': int(bool(item.get('content')))}
        item.update(classify(item, source))
        item.update(find_times(item['title'] + '。' + item['summary'] + '。' + item['content'], item['published']))
        added += bool(store.upsert(item))
    return added


def add_todos(names: list[str]) -> int:
    with db.connect() as c:
        for name in names:
            uid = c.execute('SELECT id FROM users WHERE name=?', (name,)).fetchone()[0]
            for days, time, kind, title in TODOS:
                c.execute('INSERT INTO schedule_items(id,user_id,title,due,time,kind,created) VALUES(?,?,?,?,?,?,?)',
                          (secrets.token_hex(8), uid, title, (date.today() + timedelta(days=days)).isoformat(), time, kind, store.now()))
    return len(names) * len(TODOS)


def export_notices() -> int:
    public = {s['id'] for s in SOURCES}
    with db.connect() as c:
        rows = [dict(r) for r in c.execute('SELECT * FROM notices WHERE restricted=0 ORDER BY published DESC, url')]
    out = []
    for r in rows:
        if r['source'] not in public:
            continue
        keep_text = not LISTS.search(r['title'])
        clean = lambda s, n: MAIL.sub('（邮箱见原文）', PHONE.sub('（电话见原文）', s or ''))[:n]  # noqa: E731
        out.append({'source': r['source'], 'title': r['title'], 'url': r['url'], 'published': r['published'],
                    'summary': clean(r['summary'], 200) if keep_text else '', 'content': clean(r['content'], 1500) if keep_text else ''})
    SEED.parent.mkdir(exist_ok=True)
    SEED.write_text(json.dumps(out, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    return len(out)


def main() -> None:
    settings = Settings()
    db.configure(settings.db_path)
    auth.init(); campus.init(settings.data_dir); store.init(); review.init(); schedule.init(); alerts.init()
    if '--export-notices' in sys.argv:
        print(f'已导出 {export_notices()} 条公开通知 → {SEED}')
        return
    created = add_accounts()
    print(f'数据目录：{settings.data_dir}')
    print('本地账号：' + ('新建 ' + '、'.join(created) if created else '已存在，未改动'))
    print(f'通知快照：新增 {add_notices()} 条')
    print(f'示例日程：新增 {add_todos(created)} 条')


if __name__ == '__main__':
    main()
