"""研究生课表：从研究生教育管理系统（yjsy.muc.edu.cn）读本学期排课，写进日程中心。

流程与学校网页一致：信息门户里“研究生教育管理系统”的单点登录入口 → 系统在地址里带回 token →
读学期配置（train.term）→ 读本学期排课明细（每条是具体日期 + 节次）→ 只保留本人已选的课。
同一天同一门课的连续节次合并成一条日程，如“第6-7节”。

民大的节次对应的钟点各校区不同、官网也没有统一公布，所以默认只显示“第几节”；
部署者可以用 STUDYPOD_PERIOD_TIMES="1=08:00,2=08:50,..." 配置钟点，配置后日程会带上开始时间。
同时读本人的学籍记录（培养层次、校区、入学年级、专业、学院），用于补全个人画像，让通知筛选和天气按本人情况来。
本科生课表在教务系统，暂未接入。
"""
from __future__ import annotations

import json
import os
import re
from datetime import date
from urllib.parse import parse_qs, urlparse

from server.kernel import campus

YJSY = 'https://yjsy.muc.edu.cn'
API = YJSY + '/mucgrs-service'
LEVELS = {'1': '博士', '4': '博士', '2': '硕士', '3': '硕士'}  # 字典 pycc_status：学术/专业 博士、硕士
# 信息门户“研究生教育管理系统”图标对应的单点登录入口
ENTRY = 'http://ca.muc.edu.cn/zfca?yhlx=student&login=0122579031373493777&url=https://yjsy.muc.edu.cn/#/login'


def period_times() -> dict[int, str]:
    out = {}
    for part in os.environ.get('STUDYPOD_PERIOD_TIMES', '').split(','):
        m = re.fullmatch(r'\s*(\d{1,2})\s*=\s*([01]\d|2[0-3]):([0-5]\d)\s*', part)
        if m:
            out[int(m.group(1))] = f'{m.group(2)}:{m.group(3)}'
    return out


def current_term(rows: list[dict], today: date) -> dict | None:
    """train.term 的值形如 20260824-20270124；取包含今天的学期，没有就取最近开始的一个。"""
    terms = []
    for r in rows:
        m = re.fullmatch(r'(\d{8})\d*-(\d{8})\d*', str(r.get('configValue') or ''))
        if m:
            start, end = (date(int(s[:4]), int(s[4:6]), int(s[6:8])) for s in m.groups())
            terms.append({'name': r.get('configName') or '', 'value': r['configValue'], 'start': start, 'end': end})
    now = [t for t in terms if t['start'] <= today <= t['end']]
    if now:
        return now[0]
    past = sorted((t for t in terms if t['start'] <= today), key=lambda t: t['start'])
    return past[-1] if past else None


def _teacher(raw: str) -> str:
    names = [re.sub(r'-\d+$', '', n.strip()) for n in str(raw or '').split(',') if n.strip()]
    return '、'.join(names[:2]) + ('等' if len(names) > 2 else '')


def build(plan: list[dict], chosen: list[dict], times: dict[int, str] | None = None) -> tuple[list[dict], list[dict]]:
    """排课明细 + 已选课程 → (日程条目, 课程列表)。"""
    times = times or {}
    courses = {}
    for c in chosen:
        course = c.get('course') or {}
        kcbh = course.get('kcbh') or c.get('coursekcbh')
        if kcbh:
            courses[kcbh] = {'code': kcbh, 'name': course.get('kcmc') or c.get('coursekcmc') or '',
                             'when': c.get('courseTimeInfo') or '', 'room': c.get('classRoomInfo') or '',
                             'teacher': _teacher(c.get('teacherName')), 'credit': c.get('coursekcxf')}
    slots: dict[tuple[str, str], dict] = {}
    for r in plan:
        kcbh, day = r.get('kcbh'), str(r.get('pkrq') or '')
        if kcbh not in courses or not re.fullmatch(r'\d{8}', day):
            continue
        key = (day, kcbh)
        s = slots.setdefault(key, {'periods': set(), 'room': r.get('skwz') or courses[kcbh]['room'], 'name': r.get('kcmc') or courses[kcbh]['name']})
        try:
            s['periods'].add(int(r.get('pkjc')))
        except (TypeError, ValueError):
            pass
    items = []
    for (day, kcbh), s in sorted(slots.items()):
        periods = sorted(s['periods'])
        runs, start = [], None  # 连续节次合并：6,7 → 6-7；3,4,8 → 3-4、8
        for i, p in enumerate(periods):
            if start is None:
                start = p
            if i == len(periods) - 1 or periods[i + 1] != p + 1:
                runs.append((start, p)); start = None
        for a, b in runs:
            label = f'第{a}节' if a == b else f'第{a}-{b}节'
            info = courses[kcbh]
            items.append({'title': s['name'], 'due': f'{day[:4]}-{day[4:6]}-{day[6:]}', 'time': times.get(a, ''),
                          'kind': 'class', 'note': ' · '.join(x for x in (label, s['room'], info['teacher']) if x),
                          'url': '', 'ext': f'yjsy:{kcbh}:{day}:{a}'})
    return items, list(courses.values())


async def fetch(user_id: str, student_id: str, today: date | None = None) -> dict:
    today = today or date.today()
    async with campus.Session(user_id) as s:
        r = await s.sso(ENTRY)
        # 系统回传的 token 形如 "Bearer eyJ…"（带引号和前缀），统一成纯令牌再自己加前缀
        token = (parse_qs(urlparse(str(r.url)).query).get('token') or [''])[0].replace('"', '').strip()
        if token.lower().startswith('bearer '):
            token = token[7:].strip()
        if not token:
            raise campus.CampusError('研究生系统没有返回登录令牌。本科生的课表在教务系统，暂未接入')
        headers = {'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json;charset=UTF-8'}

        async def post(path: str, body: dict) -> dict:
            resp = await s.client.post(API + path, content=json.dumps(body), headers=headers)
            data = resp.json()
            if data.get('code') not in (0, '', None):
                raise campus.CampusError('研究生系统：' + str(data.get('msg') or '请求失败')[:60])
            return data

        term = current_term((await post('/system/config/list', {'configKey': 'train.term'})).get('rows') or [], today)
        if not term:
            raise campus.CampusError('研究生系统里没有找到当前学期')
        plan = (await post('/mucgrs/coursePlanDetail/listNowTerm', {'xq': term['value'], 'xsxh': student_id,
                                                                     'params': {'pkzt': 1}})).get('rows') or []
        chosen = (await post('/mucgrs/offerCourse/listChooseByHomePage', {'pd': {'pageNum': 1, 'pageSize': 9999},
                                                                          'params': {'keyTypes': 4, 'thisTerm': ''}})).get('rows') or []
        try:
            me = ((await post('/mucgrs/studentInfo/list', {'pd': {'pageNum': 1, 'pageSize': 1}, 'xh': student_id})).get('rows') or [{}])[0]
        except (campus.CampusError, ValueError):
            me = {}
    items, courses = build(plan, chosen, period_times())
    return {'term': {'name': term['name'], 'start': term['start'].isoformat(), 'end': term['end'].isoformat()},
            'items': items, 'courses': courses, 'profile': profile_hints(me)}


def _first(me: dict, *keys: str) -> str:
    return next((str(me[k]).strip() for k in keys if str(me.get(k) or '').strip()), '')


def profile_hints(me: dict) -> dict:
    """学籍记录 → 画像提示：培养层次、校区、入学年级、专业、学院。
    字段名取自研究生系统网页自己的列定义：年级 grade、入学时间 rxsj、专业 lqzymc（录取专业）/ zymc、
    学院 lqyxsmc（录取院系所）/ deptName；按顺序取第一个有值的。"""
    hints = {'level': LEVELS.get(str(me.get('pycc') or ''), '')}
    xq = str(me.get('xq') or '').replace('校区', '').strip()
    if xq in ('海淀', '丰台', '海南'):
        hints['campus'] = xq
    year = re.search(r'20\d{2}', _first(me, 'grade', 'nj')) or re.search(r'20\d{2}', _first(me, 'rxsj', 'rxny'))
    if year:
        hints['grade'] = year.group()
    hints['major'] = _first(me, 'lqzymc', 'zymc', 'zy', 'subjectName')[:40]
    hints['college'] = _first(me, 'lqyxsmc', 'deptName', 'yxmc', 'yxsmc')[:40]
    return {k: v for k, v in hints.items() if v}
