"""校园智能体：用各模块注册的工具回答问题、生成每日简报。

- 配置了模型：OpenAI 兼容的函数调用循环（最多 4 轮），模型自己决定调用哪些工具；
- 没配模型或调用失败：规则路由（意图关键词 → 工具 → 模板回复），保证平台离线也能用。
回答里的校园信息只来自工具结果（学校官网抓取的通知、自己的论文库），不让模型凭空编。
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta

from fastapi import APIRouter, HTTPException, Request

from server.kernel.llm import LLMError
from server.kernel.module import Kernel, Module


router = APIRouter(prefix='/api/agent')
_kernel: Kernel | None = None
MAX_ROUNDS = 4
WEEK = '一二三四五六日'


def _today() -> str:
    d = date.today()
    return f'{d.isoformat()}（星期{WEEK[d.weekday()]}）'


def _system(user: dict) -> str:
    p = user.get('profile') or {}
    who = '、'.join(x for x in (p.get('level'), p.get('grade') and f'{p["grade"]}级', p.get('campus') and f'{p["campus"]}校区',
                                 p.get('college')) if x) or '未填写画像'
    return (f'你是“民大智学舱”的校园智能体，服务中央民族大学的学生。今天是 {_today()}。当前同学：{user.get("display") or user["name"]}（{who}）。\n'
            '规则：\n1. 涉及学校通知、截止时间、办事入口时，必须先调用工具，只依据工具结果回答，并给出通知标题和日期；工具里没有的就直说没查到，并建议去官网核实。\n'
            '2. 涉及我的论文、笔记、阅读进度时调用论文工具。\n3. 回答用简洁的中文，先给结论，再列要点；日期写成“12月20日（周五）”这样的格式。\n'
            '4. 问政策、条件、流程、材料、时间时，先调用 search_knowledge，引用原文并写出出处标题；原文没有的不要编。\n'
            '5. 同学要求记待办、提醒、安排时调用 add_schedule_item，相对日期按今天换算成 YYYY-MM-DD；问日程、这周安排时调用 my_schedule。\n'
            '6. 问课表、今天/明天有什么课时调用 my_schedule 并传 kind=class；问天气、穿衣、空气质量时调用 weather；'
            '问网费、流量、电费、电量、校园卡（一卡通）余额和消费时调用 utility_balance。\n'
            '7. 本平台是非官方学生项目，信息以学校各部门官网为准。')


# ---------- 规则路由（无模型时） ----------
INTENTS = [
    ('add_todo', ('提醒我', '加个待办', '加一个待办', '加入日程', '加到日程', '记一下', '帮我记', '添加日程', '新建待办')),
    ('classes', ('课表', '有什么课', '有课吗', '几节课', '哪节课', '什么课', '上课', '去哪上课')),
    ('weather', ('天气', '穿什么', '穿衣', '冷不冷', '热不热', '下雨', '带伞', '空气质量', '雾霾', '气温', '降温', '下雪')),
    ('utilities', ('网费', '流量', '电费', '电量', '没电', '欠费', '还剩多少电', '充电费', '校园卡', '一卡通', '饭卡', '卡里')),
    ('deadlines', ('截止', 'ddl', 'DDL', '到期', '要交', '日程', '待办', '安排', '提醒', '这周', '本周', '下周', '最近要', '逾期')),
    ('notes', ('笔记', '摘录', '划线')),
    ('papers', ('论文', '文献', 'paper', '在读', '读到', '待读', '阅读进度')),
    ('links', ('官网', '网站', '入口', '链接', '在哪查', '去哪', '哪里查', '网址')),
    ('brief', ('简报', '概览', '今天有什么', '有什么新', '早报')),
    ('knowledge', ('条件', '流程', '怎么', '如何', '要求', '材料', '规定', '能不能', '可不可以', '是否', '需要什么', '办理', '申请',
                   '标准', '多少', '几天', '哪里', '什么时候', '几号', '何时', '办法')),
]
WEEKDAY = {'一': 0, '二': 1, '三': 2, '四': 3, '五': 4, '六': 5, '日': 6, '天': 6}


def parse_day(text: str, today: date | None = None) -> tuple[str, str, str]:
    """从口语里解析日期和时间 → (YYYY-MM-DD 或 '', HH:MM 或 '', 去掉日期时间后的文字)。"""
    today = today or date.today()
    day, rest = None, text
    m = re.search(r'(20\d{2})[-/.年](\d{1,2})[-/.月](\d{1,2})[日号]?', rest)
    if m:
        day = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    if not day and (m := re.search(r'(\d{1,2})\s*月\s*(\d{1,2})\s*[日号]?', rest)):
        day = date(today.year, int(m.group(1)), int(m.group(2)))
        if day < today:
            day = date(today.year + 1, day.month, day.day)
    if not day and (m := re.search(r'(下下|下)?(?:周|星期|礼拜)([一二三四五六日天])', rest)):
        offset = {None: 0, '下': 7, '下下': 14}[m.group(1)]
        base = today - timedelta(days=today.weekday()) + timedelta(days=offset)
        day = base + timedelta(days=WEEKDAY[m.group(2)])
        if day < today:
            day += timedelta(days=7)
    if not day and (m := re.search(r'大后天|后天|明天|今天|今晚', rest)):
        day = today + timedelta(days={'今天': 0, '今晚': 0, '明天': 1, '后天': 2, '大后天': 3}[m.group(0)])
    if not day and (m := re.search(r'(?<![\d月])(\d{1,2})\s*[号日]', rest)):
        try:
            day = date(today.year, today.month, int(m.group(1)))
        except ValueError:
            day = None
        if day and day < today:
            day = date(today.year + (today.month == 12), today.month % 12 + 1, day.day)
    if m and day:
        rest = rest[:m.start()] + rest[m.end():]
    time = ''
    if (t := re.search(r'([01]?\d|2[0-3])[:：]([0-5]\d)', rest)):
        time, rest = f'{int(t.group(1)):02d}:{t.group(2)}', rest[:t.start()] + rest[t.end():]
    elif (t := re.search(r'(上午|下午|晚上)?\s*(\d{1,2})\s*点(半)?', rest)):
        h = int(t.group(2)) + (12 if t.group(1) in ('下午', '晚上') and int(t.group(2)) < 12 else 0)
        if h < 24:
            time, rest = f'{h:02d}:{"30" if t.group(3) else "00"}', rest[:t.start()] + rest[t.end():]
    return (day.isoformat() if day else ''), time, rest
FILLER = re.compile(r'(请问|帮我|帮忙|麻烦|查一下|查查|看看|看一下|搜一下|找一下|最近|近期|有没有|有什么|有哪些|什么时候|关于|相关|的|通知|消息|公告|吗|呢|吧|了|一下|我想|想知道|知道|学校|民大|[？?。，,！!\s])')
STAFF_WORDS = ('维修', '工程', '招聘', '申报', '经费', '报销', '审计', '聘任', '比选', '招标', '采购', '中选', '中标')
BASE_WORDS = {'六级', '四级', '英语', '计算机', '保研', '奖学金', '讲座', '宣讲', '双选会', '选课', '补考', '缓考', '答辩', '校园网', '停水', '停电'}
_categories: list[tuple[str, tuple[str, ...]]] = []  # 各模块通过 Module.vocab 提供的分类词表，启动时汇总
_known_words: list[str] = sorted(BASE_WORDS, key=len, reverse=True)


def _load_vocab(kernel: Kernel) -> None:
    global _categories, _known_words
    _categories = [(name, words) for m in kernel.ordered() for name, words in m.vocab.items()]
    _known_words = sorted({w for _, ws in _categories for w in ws if w not in STAFF_WORDS} | BASE_WORDS, key=len, reverse=True)


# 口语 → (检索词, 分类)
SYNONYMS = {'比赛': ('', '竞赛创新'), '竞赛': ('', '竞赛创新'), '找工作': ('', '就业实习'), '工作': ('', '就业实习'),
            '招聘': ('', '就业实习'), '出国': ('', '交流留学'), '活动': ('', '讲座活动'), '考试': ('考试', '考试成绩'),
            '奖学': ('奖学金', '奖助评优'), '资助': ('', '奖助评优'), '毕业': ('毕业', ''), '网络': ('校园网', '生活服务')}


def _intent(text: str) -> str:
    for name, words in INTENTS:
        if any(w in text for w in words):
            return name
    return 'notices'


def _terms(text: str) -> tuple[str, str]:
    """→ (检索词, 分类)。优先用已知的校园词汇，否则用去掉虚词后的剩余部分。"""
    hits = [w for w in _known_words if w in text]
    tag = next((name for name, ws in _categories if any(w in text for w in ws) and name != '行政事务'), '')
    for word, (term, syn_tag) in SYNONYMS.items():
        if word in text:
            tag = tag or syn_tag
            if term and not hits:
                hits = [term]
            elif not term and not hits:
                return '', tag
    if hits:
        return hits[0], tag
    rest = FILLER.sub('', text)
    return rest[:8], tag


def _fmt_day(iso: str) -> str:
    try:
        d = date.fromisoformat(iso)
    except ValueError:
        return iso
    delta = (d - date.today()).days
    rel = {0: '今天', 1: '明天', 2: '后天'}.get(delta, f'{delta} 天后' if delta > 0 else f'{-delta} 天前')
    return f'{d.month}月{d.day}日（周{WEEK[d.weekday()]}，{rel}）'


async def _rules(user: dict, text: str) -> dict:
    k = _kernel
    intent, steps, cards = _intent(text), [], []

    async def call(name, **args):
        if not k.tool(name):
            return {}
        result = await k.call(name, user, **args)
        steps.append({'tool': name, 'args': args, 'summary': _summarize(name, result)})
        cards.extend(_cards(name, result))
        return result

    if intent == 'add_todo' and k.tool('add_schedule_item'):
        due, time, rest = parse_day(text)
        title = re.sub(r'(请|帮我|帮忙|提醒我|加个待办|加一个待办|加入日程|加到日程|记一下|帮我记|添加日程|新建待办|一下|在|要|：|:|，|,|。)', '', rest).strip() or '待办事项'
        kind = 'homework' if '作业' in text else 'exam' if ('考试' in text or '测验' in text) else 'paper' if '论文' in text else 'todo'
        if not due:
            reply = '要记到哪一天？可以这样说：“提醒我下周三交软件体系结构作业”或“12月20日 考英语六级”。'
        else:
            r = await call('add_schedule_item', title=title, due=due, kind=kind, time=time)
            reply = r.get('error') or f'已加入日程：**{_fmt_day(due)}**{" " + time if time else ""} · {title}\n\n可以在「日程中心」里修改，或导出到手机日历。'
        return {'reply': reply, 'steps': steps, 'cards': cards, 'mode': 'rules'}
    if intent == 'classes' and k.tool('my_schedule'):
        one_day = next((w for w in ('今天', '明天', '后天') if w in text), '')
        days = {'今天': 0, '明天': 1, '后天': 2}.get(one_day, 7)
        r = await call('my_schedule', days=max(days, 1), kind='class')
        want = (date.today() + timedelta(days=days)).isoformat() if one_day else ''
        items = [i for i in r.get('upcoming', []) if not want or i['due'] == want]
        if not items and not user.get('campus'):
            reply = '还没有你的课表。先在「我的」页面用学号登录校园账号，课表会自动同步进日程（目前支持研究生课表）。'
        elif not items:
            reply = f'{one_day or "未来 7 天"}没有课。如果课表还没同步，在「日程中心」点“同步课表”。'
        else:
            lines = [f'- **{_fmt_day(i["due"])}** {i["title"]}' + (f'（{i["note"]}）' if i.get('note') else '') for i in items[:12]]
            reply = f'{one_day or "未来 7 天"}共有 {len(items)} 节（段）课：\n' + '\n'.join(lines)
        return {'reply': reply, 'steps': steps, 'cards': cards, 'mode': 'rules'}
    if intent == 'weather' and k.tool('weather'):
        r = await call('weather')
        reply = r.get('summary') or '暂时取不到天气。'
        days = r.get('days') or []
        if len(days) > 1:
            reply += '\n\n接下来几天：\n' + '\n'.join(f'- {_fmt_day(d["date"])}：{d["text"]}，{d["min"]:.0f}~{d["max"]:.0f}°C' +
                                                  (f'，降水概率 {d["rain_prob"]}%' if d.get('rain_prob') else '') for d in days[1:4])
        return {'reply': reply, 'steps': steps, 'cards': cards, 'mode': 'rules'}
    if intent == 'utilities' and k.tool('utility_balance'):
        r = await call('utility_balance')
        reply = (f'**网费**：{r["network"]}。\n\n**电费**：{r["power"]}。\n\n**校园卡**：{r["ecard"]}。' +
                 ('\n\n⚠️ 电量已低于你设的提醒线，记得充值：[打开官方电费页面](' + r["power_url"] + ')' if r.get('low_power') else '') +
                 '\n\n详细的流量、读数历史和消费明细见「生活舱」页面。')
        return {'reply': reply, 'steps': steps, 'cards': cards, 'mode': 'rules'}
    if intent == 'deadlines' and k.tool('my_schedule'):
        days = 7 if any(w in text for w in ('这周', '本周')) else 30
        r = await call('my_schedule', days=days)
        up, over = r.get('upcoming', []), r.get('overdue', [])
        label = {'class': '课程', 'todo': '待办', 'homework': '作业', 'exam': '考试', 'paper': '读论文', 'notice': '通知截止', 'event': '活动'}
        if not up and not over:
            reply = f'未来 {days} 天没有日程。可以对我说“提醒我周五交作业”，或在「校园通知」里给感兴趣的通知点“加入日程”。'
        else:
            lines = [f'- **{_fmt_day(i["due"])}**{" " + i["time"] if i["time"] else ""} · {label.get(i["kind"], "待办")}：{i["title"]}' for i in up[:10]]
            reply = (f'⚠️ 有 {len(over)} 个逾期未完成：' + '、'.join(i['title'] for i in over[:3]) + '\n\n' if over else '') + \
                    (f'未来 {days} 天共 {len(up)} 项：\n' + '\n'.join(lines) if up else '') + '\n\n完整日历见「日程中心」。'
        return {'reply': reply, 'steps': steps, 'cards': cards, 'mode': 'rules'}
    if intent == 'knowledge' and k.tool('search_knowledge'):
        r = await call('search_knowledge', query=text, k=4)
        passages = r.get('passages', [])
        if passages:
            parts = []
            for ps in passages[:2]:
                snippet = ps['text'] if len(ps['text']) <= 240 else ps['text'][:240] + '…'
                src = '学校官网通知' if ps['kind'] == 'notice' else '知识库文档'
                parts.append(f'> {snippet}\n\n—— 《{ps["title"]}》（{src}{"，" + ps["published"] if ps.get("published") else ""}）')
            reply = '在知识库里找到最相关的原文：\n\n' + '\n\n'.join(parts) + '\n\n以上是原文摘录，具体以官网和最新通知为准。配置大模型后我可以把多段原文整理成直接的回答。'
            return {'reply': reply, 'steps': steps, 'cards': cards, 'mode': 'rules'}
        intent = 'notices'  # 知识库没找到就退回通知检索
    if intent == 'deadlines':
        days = 7 if any(w in text for w in ('这周', '本周')) else 30
        r = await call('upcoming_deadlines', days=days)
        items = r.get('deadlines', [])
        if not items:
            reply = f'未来 {days} 天里，没有从学校通知中识别到与你相关的截止日期。'
        else:
            lines = [f'- **{_fmt_day(d["due"])}** {"截止" if d["due_kind"] == "deadline" else "活动"}：{d["title"]}' for d in items[:8]]
            reply = f'未来 {days} 天与你相关的时间节点有 {len(items)} 个：\n' + '\n'.join(lines) + '\n\n可以在「校园通知 → 截止提醒」导出到手机日历。'
    elif intent == 'papers':
        q, _ = _terms(text.replace('论文', '').replace('文献', ''))
        r = await call('search_my_papers', query=q) if q and len(q) >= 2 else await call('reading_queue')
        papers = r.get('papers') or (r.get('reading', []) + r.get('to_read', []))
        if not k.tool('search_my_papers'):
            reply = '论文模块未启用。'
        elif not papers:
            reply = '你的论文库里还没有匹配的论文。可以去「论文研读」设置研究方向，获取每日推荐。'
        else:
            reply = '你的论文库里：\n' + '\n'.join(f'- 《{p["title"]}》' + (f'（{p["status"]}' + (f'，读到第 {p["read_page"]} 页' if p.get('read_page') else '') + '）' if p.get('status') else '') for p in papers[:6])
    elif intent == 'notes':
        r = await call('recent_paper_notes', limit=5)
        notes = r.get('notes', [])
        reply = ('最近的论文笔记：\n' + '\n'.join(f'- 《{n["paper"]}》p.{n["page"] or "-"}：{n["text"] or n["quote"]}' for n in notes)) if notes else '还没有论文笔记。'
    elif intent == 'links':
        r = await call('official_links')
        reply = '学校相关部门的官方入口：\n' + '\n'.join(f'- [{l["name"]}]({l["url"]})' for l in r.get('links', []))
    elif intent == 'brief':
        b = await build_brief(user)
        return {'reply': b['text'], 'steps': [{'tool': 'daily_brief', 'args': {}, 'summary': '汇总各模块状态'}], 'cards': b['cards'], 'mode': 'rules'}
    else:
        q, tag = _terms(text)
        r = await call('search_notices', query=q, tag=tag, days=365)
        items = r.get('notices', [])
        if not items and tag:
            r = await call('search_notices', query='', tag=tag, days=365)
            items = r.get('notices', [])
        if not items:
            reply = f'在近一年的学校官网通知里没找到和「{q or text}」相关、且与你有关的内容。可以换个说法，或到「校园通知」切换到“全部”查看。'
        else:
            lines = []
            for n in items[:3]:
                due = n.get('deadline') or ''
                extra = ''
                if due:
                    extra = f'，**截止 {_fmt_day(due)}**' if due >= date.today().isoformat() else f'，已于 {_fmt_day(due).split("（")[0]} 截止'
                lines.append(f'- **{n["title"]}**（{n["source_name"]}，{n["published"] or "日期未知"}{extra}）')
            more = f'\n\n其余 {len(items) - 3} 条见下方卡片，点开可看官网原文。' if len(items) > 3 else ''
            reply = f'找到 {len(items)} 条与你相关的通知，按相关度排在前面的是：\n' + '\n'.join(lines) + more
    return {'reply': reply, 'steps': steps, 'cards': cards, 'mode': 'rules'}


def _summarize(name: str, result: dict) -> str:
    if 'error' in result:
        return result['error']
    if 'added' in result:
        return '已添加 1 项'
    if 'upcoming' in result:
        return f'未来 {len(result["upcoming"])} 项，逾期 {len(result["overdue"])} 项'
    if 'summary' in result and 'dress' in result:
        return '已取到校区天气'
    if 'network' in result and 'power' in result:
        return '已读取网费、电费和校园卡'
    for key, label in (('notices', '条通知'), ('deadlines', '个时间节点'), ('papers', '篇论文'), ('notes', '条笔记'), ('links', '个入口'), ('passages', '段原文')):
        if key in result:
            return f'{len(result[key])} {label}'
    if 'reading' in result:
        return f'在读 {len(result["reading"])} 篇，待读 {len(result["to_read"])} 篇'
    return '完成'


def _cards(name: str, result: dict) -> list[dict]:
    out = []
    for n in result.get('notices', [])[:6]:
        out.append({'type': 'notice', 'id': n['id'], 'title': n['title'], 'meta': f'{n["source_name"]} · {n["published"]}', 'url': n['url'], 'deadline': n.get('deadline', '')})
    for d in result.get('deadlines', [])[:6]:
        out.append({'type': 'deadline', 'id': d['id'], 'title': d['title'], 'meta': ('截止 ' if d['due_kind'] == 'deadline' else '活动 ') + d['due'], 'url': d['url'], 'deadline': d['due']})
    for p in (result.get('papers') or result.get('reading', []) + result.get('to_read', []))[:4]:
        out.append({'type': 'paper', 'id': p['id'], 'title': p['title'], 'meta': p.get('status') or ''})
    seen_docs = set()
    for i, ps in enumerate(result.get('passages', [])[:6]):
        if ps['title'] in seen_docs:
            continue
        seen_docs.add(ps['title'])
        out.append({'type': 'doc', 'id': f'{ps["title"]}-{i}', 'title': ps['title'], 'meta': ('官网通知' if ps['kind'] == 'notice' else '知识库文档') + (f' · {ps["published"]}' if ps.get('published') else ''), 'url': ps.get('url', '')})
    if 'added' in result:
        a = result['added']
        out.append({'type': 'schedule', 'id': a['id'], 'title': a['title'], 'meta': '已加入日程 · ' + a['due'] + (' ' + a['time'] if a['time'] else '')})
    for i in (result.get('overdue', []) + result.get('upcoming', []))[:6]:
        out.append({'type': 'schedule', 'id': i['id'], 'title': i['title'], 'meta': i['due'] + (' ' + i['time'] if i['time'] else ''), 'url': i.get('url', '')})
    return out


# ---------- 模型模式 ----------
async def _llm(user: dict, history: list[dict]) -> dict:
    k = _kernel
    tools = [{'type': 'function', 'function': {'name': t.name, 'description': t.description, 'parameters': t.parameters}} for t in k.tools()]
    messages = [{'role': 'system', 'content': _system(user)}] + history
    steps, cards, reply = [], [], ''
    for _ in range(MAX_ROUNDS):
        msg = await k.llm.chat(messages, tools)
        calls = msg.get('tool_calls') or []
        if not calls:
            reply = (msg.get('content') or '').strip()
            break
        messages.append({'role': 'assistant', 'content': msg.get('content') or '', 'tool_calls': calls})
        for c in calls[:4]:
            name = c.get('function', {}).get('name', '')
            try:
                args = json.loads(c['function'].get('arguments') or '{}')
            except ValueError:
                args = {}
            tool = k.tool(name)
            allowed = set((tool.parameters.get('properties') or {}).keys()) if tool else set()
            args = {a: v for a, v in args.items() if a in allowed} if isinstance(args, dict) else {}
            try:
                result = await k.call(name, user, **args)
            except TypeError as exc:
                result = {'error': f'参数错误：{exc}'}
            steps.append({'tool': name, 'args': args, 'summary': _summarize(name, result)})
            cards.extend(_cards(name, result))
            messages.append({'role': 'tool', 'tool_call_id': c.get('id', name), 'content': json.dumps(result, ensure_ascii=False)[:6000]})
    else:
        msg = await k.llm.chat(messages + [{'role': 'user', 'content': '请根据以上工具结果直接回答。'}])
        reply = (msg.get('content') or '').strip()
    seen, uniq = set(), []
    for c in cards:
        if (c['type'], c['id']) not in seen:
            seen.add((c['type'], c['id'])); uniq.append(c)
    return {'reply': reply or '（模型没有给出回答）', 'steps': steps, 'cards': uniq[:8], 'mode': 'llm'}


@router.post('/chat')
async def chat(request: Request):
    body = await request.json()
    history = [{'role': m['role'], 'content': str(m.get('content', ''))[:2000]} for m in (body.get('messages') or [])
               if m.get('role') in ('user', 'assistant') and m.get('content')][-10:]
    if not history or history[-1]['role'] != 'user':
        raise HTTPException(400, '请输入问题')
    user = request.state.user
    if _kernel.llm.available:
        try:
            return await _llm(user, history)
        except LLMError as exc:
            result = await _rules(user, history[-1]['content'])
            result['notice'] = f'模型暂不可用（{exc}），已切换为离线模式回答。'
            return result
    return await _rules(user, history[-1]['content'])


async def build_brief(user: dict) -> dict:
    hour = datetime.now().hour
    hello = '早上好' if hour < 11 else '中午好' if hour < 14 else '下午好' if hour < 18 else '晚上好'
    parts = {m.id: await m.brief(user) for m in _kernel.ordered() if m.brief}
    lines, cards = [f'{hello}，{user.get("display") or user["name"]}！今天是 {_today()}。'], []
    if (parts.get('weather') or {}).get('ok'):
        lines.append(parts['weather']['text'])
    n = parts.get('notices') or {}
    if n:
        lines.append(f'近 7 天有 {len(n["new_notices"])} 条值得你看的新通知' + (f'，另有 {n["counts"]["filtered"]} 条面向教职工的已帮你过滤。' if n['counts']['filtered'] else '。'))
        for item in n['new_notices'][:3]:
            lines.append(f'- {item["title"]}（{item["source_name"]}）')
            cards.append({'type': 'notice', 'id': item['id'], 'title': item['title'], 'meta': item['source_name'], 'url': item['url'], 'deadline': item.get('deadline', '')})
        if n['deadlines']:
            lines.append('即将到来的时间节点：')
            for d in n['deadlines'][:3]:
                lines.append(f'- {_fmt_day(d["due"])}：{d["title"]}')
    p = parts.get('papers') or {}
    if p.get('reading'):
        r = p['reading'][0]
        lines.append(f'继续读：《{r["title"]}》' + (f'，上次读到第 {r["read_page"]} 页。' if r.get('read_page') else '。'))
    elif p.get('to_read'):
        lines.append(f'论文库里有 {len(p["to_read"])} 篇待读，先从《{p["to_read"][0]["title"]}》开始？')
    return {'text': '\n'.join(lines), 'cards': cards, 'parts': parts}


@router.get('/brief')
async def brief(request: Request):
    return await build_brief(request.state.user)


@router.get('/suggestions')
async def suggestions(request: Request):
    p = (request.state.user.get('profile') or {})
    base = ['这周有哪些安排？', '今天穿什么？', '最近有什么讲座或比赛？', '网费、电费和校园卡还剩多少？', '奖学金申请有什么条件？',
            '提醒我下周三交课程作业', '我在读哪些论文？']
    if request.state.user.get('campus'):
        base.insert(1, '明天有什么课？')
    if p.get('level') == '本科':
        base.insert(1, '选课和考试有什么新通知？')
    if p.get('level') in ('硕士', '博士'):
        base.insert(1, '研究生院最近发了什么？')
    if p.get('grade') and p['grade'].isdigit() and int(p['grade']) + 4 <= date.today().year + 1:
        base.insert(2, '有哪些选调和招聘信息？')
    return {'items': base[:7], 'llm': _kernel.llm.describe()}


async def startup(kernel: Kernel):
    global _kernel
    _kernel = kernel
    _load_vocab(kernel)


def create() -> Module:
    return Module(id='agent', name='校园智能体', icon='sparkles', order=30,
                  description='问通知、查截止、找论文：调用各模块工具回答，答案可追溯到原文。',
                  router=router, startup=startup)
