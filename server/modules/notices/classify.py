"""判断一条通知“值不值得学生看”。

做法是可解释的加权规则（规则引擎），而不是黑盒：
1. 基础分 = 50 + 来源先验 + 学生信号 − 教职工信号；
2. 称呼语（“全体教职工：”“各位同学：”）是最强的受众信号；
3. 再按个人画像（本科/研究生、年级、校区、学院）做个性化加减分。
每一处加减分都会记下理由，前端以标签形式展示“为什么推荐/为什么过滤”。
"""
from __future__ import annotations

import re
from datetime import date, timedelta

# (关键词, 权重)。权重 3 = 几乎可以确定，1 = 弱信号。
STUDENT_SIGNALS: list[tuple[str, int]] = [
    ('学生', 2), ('本科生', 3), ('研究生', 2), ('新生', 3), ('毕业生', 3), ('同学', 3), ('应届', 3), ('级本科', 3),
    ('奖学金', 3), ('助学金', 3), ('助学贷款', 3), ('勤工助学', 3), ('困难认定', 3), ('评优', 2),
    ('考试', 2), ('期末', 2), ('补考', 3), ('缓考', 3), ('重修', 3), ('四六级', 3), ('CET', 3), ('等级考试', 3), ('普通话', 2),
    ('选课', 3), ('退课', 3), ('成绩', 2), ('学分', 2), ('学籍', 3), ('转专业', 3), ('辅修', 3), ('双学位', 3), ('微专业', 3),
    ('推免', 3), ('保研', 3), ('考研', 3), ('复试', 2), ('调剂', 2), ('夏令营', 3), ('冬令营', 3),
    ('学位论文', 2), ('答辩', 2), ('开题', 2), ('毕业论文', 3), ('毕业设计', 3), ('图像采集', 3),
    ('竞赛', 2), ('大赛', 2), ('挑战杯', 3), ('互联网+', 3), ('创新创业', 2), ('大创', 3), ('数学建模', 3),
    ('讲座', 3), ('讲堂', 3), ('讲坛', 3), ('学术报告', 2), ('报告会', 1), ('论坛', 1), ('沙龙', 2), ('工作坊', 2), ('分享会', 2),
    ('招募', 2), ('志愿者', 3), ('社会实践', 3), ('支教', 2),
    ('就业', 2), ('实习', 3), ('招聘会', 3), ('双选会', 3), ('宣讲会', 3), ('选调', 3), ('西部计划', 3), ('求职', 3), ('生涯', 2), ('推介手册', 2),
    ('交换', 2), ('交流项目', 3), ('留学', 2), ('暑期学校', 3), ('访学', 1), ('联合培养', 2), ('公派', 2), ('游学', 3),
    ('宿舍', 2), ('学生公寓', 1), ('校园卡', 2), ('校园网', 2), ('上网账号', 2), ('图书馆', 1), ('借阅', 2), ('校历', 3),
    ('放假', 2), ('返校', 3), ('离校', 3), ('军训', 3), ('体测', 3), ('体质健康', 3), ('医保', 2), ('心理', 2), ('反诈', 2), ('征兵', 3), ('入伍', 3),
    ('实验班', 3), ('选拔', 1), ('培训', 1),
]

STAFF_SIGNALS: list[tuple[str, int]] = [
    ('比选', 4), ('招标', 4), ('采购', 4), ('中标', 4), ('中选', 4), ('成交', 3), ('询价', 4), ('磋商', 4), ('单一来源', 4), ('供应商', 4),
    ('维修项目', 3), ('改造工程', 3), ('工程', 2), ('施工', 3), ('监理', 3), ('设计服务', 3), ('物业', 2), ('委托管理', 3), ('抢修', 2),
    ('拟引进', 4), ('高层次人才', 4), ('公开招聘', 3), ('非事业编制', 4), ('合同制职工', 4), ('人才引进', 3), ('事业编制', 3),
    ('职称', 4), ('岗位聘用', 4), ('聘任', 3), ('干部', 3), ('任前公示', 4), ('处级', 4), ('科级', 4), ('述职', 3), ('考核', 1),
    ('教职工', 3), ('在职', 2), ('离退休', 4), ('工会', 3), ('教代会', 4),
    ('项目申报', 3), ('基金', 2), ('课题', 2), ('结项', 3), ('经费', 3), ('报销', 3), ('预算', 3), ('决算', 3), ('审计', 4), ('资产', 3),
    ('教学成果', 3), ('教材研究', 3), ('教改', 3), ('一流课程', 3), ('课程思政', 2), ('教师', 2), ('青年教师', 3), ('教学比赛', 3), ('督导', 3),
    ('云盘', 1), ('办公', 1),
    ('课酬', 4), ('课时费', 4), ('教学管理', 3), ('排课', 2), ('教学质量评价', 2),  # 门户教学通知里常见的教师/院系事务
]

# 称呼语：通知正文第一句往往直接点名对象
SALUTE_STAFF = re.compile(r'^(全体)?(教职工|在职教职工|各单位|各部门|各学院|各单位、各部门|各二级单位|全体教师|各位老师)[，,、：:；; ]')
SALUTE_STUDENT = re.compile(r'(各位同学|全体同学|同学们|全体学生|全体本科生|全体研究生|各位新生|毕业生同学)[，,：:！!]')
SALUTE_BOTH = re.compile(r'(各位老师、各位同学|老师们、同学们|全校师生|广大师生|各位师生|老师、同学)')

CATEGORIES: list[tuple[str, tuple[str, ...]]] = [
    ('考试成绩', ('考试', '期末', '补考', '缓考', '成绩', '四六级', 'CET', '等级考试', '普通话', '重修')),
    ('选课学籍', ('选课', '退课', '学籍', '转专业', '辅修', '双学位', '微专业', '学分', '培养方案', '课表', '校历', '教学平台', '学习进度')),
    ('奖助评优', ('奖学金', '助学金', '贷款', '困难认定', '评优', '三好', '优秀学生', '荣誉称号')),
    ('竞赛创新', ('竞赛', '大赛', '挑战杯', '互联网+', '创新创业', '大创', '建模')),
    ('讲座活动', ('讲座', '讲堂', '讲坛', '学术报告', '报告会', '论坛', '沙龙', '工作坊', '分享会', '展览', '演出', '晚会', '培训')),
    ('就业实习', ('就业', '实习', '招聘会', '双选会', '宣讲', '选调', '求职', '西部计划', '生涯', '引才', '推介手册')),
    ('升学深造', ('推免', '保研', '考研', '复试', '调剂', '夏令营', '冬令营', '实验班')),
    ('学位论文', ('学位', '答辩', '开题', '毕业论文', '毕业设计', '查重', '盲审', '图像采集')),
    ('交流留学', ('交换', '交流项目', '留学', '出国', '境外', '暑期学校', '公派', '联合培养', '游学', '海外')),
    ('生活服务', ('宿舍', '公寓', '停水', '停电', '供暖', '校园卡', '一卡通', '校园网', '上网账号', 'VPN', '邮箱', '云盘', '图书馆', '食堂', '医保', '体检', '班车')),
    ('安全健康', ('心理', '安全', '反诈', '防诈骗', '消防', '疫苗', '健康', '体测')),
    ('志愿实践', ('志愿', '社会实践', '三下乡', '支教', '招募')),
    ('行政事务', ('比选', '招标', '采购', '中选', '中标', '维修', '工程', '拟引进', '招聘', '职称', '申报', '经费', '报销', '审计', '聘任')),
]
TAGS = [name for name, _ in CATEGORIES]
CAMPUSES = {'海淀': ('海淀校区',), '丰台': ('丰台校区',), '海南': ('海南校区', '海南研究院', '陵水', '黎安')}


def _hits(text: str, signals: list[tuple[str, int]]) -> tuple[int, list[str]]:
    total, words = 0, []
    for word, weight in signals:
        if word in text:
            total += weight
            words.append(word)
    return total, words


def classify(item: dict, source: dict) -> dict:
    """返回 {audience, base_score, tags, reasons}；不依赖用户，抓取时算一次存库。"""
    title = item.get('title', '')
    body = (item.get('summary') or '') + ' ' + (item.get('content') or '')[:600]
    lead = body.strip()[:40]
    reasons: list[dict] = []

    st_t, st_tw = _hits(title, STUDENT_SIGNALS)
    sf_t, sf_tw = _hits(title, STAFF_SIGNALS)
    st_b, _ = _hits(body, STUDENT_SIGNALS)
    sf_b, _ = _hits(body, STAFF_SIGNALS)
    # 标题信号权重是正文的 2 倍，正文只取一个封顶的弱贡献，避免长文堆词
    student = st_t * 2 + min(st_b, 6)
    staff = sf_t * 2 + min(sf_b, 6)

    score = 50 + source.get('prior', 0)
    if source.get('prior'):
        reasons.append({'kind': 'source', 'text': source['name'], 'delta': source['prior']})

    # 关键词部分（封顶），再单独加称呼语部分；展示的每一项加减分加起来就等于最终分
    kw_plus, kw_minus = round(min(student, 30) * 1.5), round(min(staff, 30) * 1.5)
    score += kw_plus - kw_minus
    if st_tw or kw_plus:
        reasons.append({'kind': 'student', 'text': '、'.join(st_tw[:3]) or '正文提到学生事务', 'delta': kw_plus})
    if sf_tw or kw_minus:
        reasons.append({'kind': 'staff', 'text': '、'.join(sf_tw[:3]) or '正文提到行政事务', 'delta': -kw_minus})

    if SALUTE_BOTH.search(lead):
        student += 4; score += 6
        reasons.append({'kind': 'salute', 'text': '面向全校师生', 'delta': 6})
    elif SALUTE_STUDENT.search(lead):
        student += 10; score += 15
        reasons.append({'kind': 'salute', 'text': '称呼语点名同学', 'delta': 15})
    elif SALUTE_STAFF.search(lead):
        staff += 10; score -= 15
        reasons.append({'kind': 'salute', 'text': '称呼语面向教职工/各单位', 'delta': -15})

    if staff >= 6 and staff > student * 1.5:
        audience = 'staff'
    elif student >= 4 and student >= staff:
        audience = 'student'
    else:
        audience = 'general'
    if source.get('audience') in ('undergrad', 'graduate', 'student') and audience == 'general':
        audience = 'student'

    tags = [name for name, words in CATEGORIES if any(w in title for w in words)]
    if not tags:
        tags = [name for name, words in CATEGORIES if any(w in body for w in words)][:1]
    if not tags and source.get('default_tag'):
        tags = [source['default_tag']]
    if audience != 'staff':
        tags = [t for t in tags if t != '行政事务'] or tags
    if score > 100 or score < 0:  # 封顶时补一条说明，保证明细之和等于展示分
        reasons.append({'kind': 'cap', 'text': '分数封顶' if score > 100 else '分数保底', 'delta': (100 if score > 100 else 0) - round(score)})
    return {
        'audience': audience,
        'base_score': max(0, min(100, round(score))),
        'tags': tags[:3],
        'reasons': reasons,
    }


def personalize(row: dict, profile: dict | None, source: dict | None) -> tuple[int, list[dict]]:
    """在基础分上叠加个人画像。profile = {level: 本科|硕士|博士, grade: 入学年份, campus, college}。"""
    score, extra = row['base_score'], []
    if not profile:
        return score, extra
    text = row['title'] + ' ' + (row.get('summary') or '')
    level = profile.get('level') or ''
    src_aud = (source or {}).get('audience')
    if level == '本科':
        if src_aud == 'graduate' and '本科' not in text:
            score -= 18; extra.append({'kind': 'profile', 'text': '研究生事务', 'delta': -18})
        if '研究生' in row['title'] and '本科' not in row['title']:
            score -= 10; extra.append({'kind': 'profile', 'text': '面向研究生', 'delta': -10})
    elif level in ('硕士', '博士'):
        if src_aud == 'graduate':
            score += 10; extra.append({'kind': 'profile', 'text': '研究生院', 'delta': 10})
        if src_aud == 'undergrad' and '研究生' not in text:
            score -= 12; extra.append({'kind': 'profile', 'text': '本科生事务', 'delta': -12})
        if '本科' in row['title'] and '研究生' not in row['title']:
            d = -20 if re.search(r'本科(生|毕业|教学|招生)', row['title']) else -10
            score += d; extra.append({'kind': 'profile', 'text': '面向本科生', 'delta': d})
        if '研究生' in row['title'] and '本科' not in row['title'] and src_aud != 'graduate':
            score += 8; extra.append({'kind': 'profile', 'text': '面向研究生', 'delta': 8})

    grade = str(profile.get('grade') or '')
    if grade.isdigit():
        g = int(grade)
        years = {'本科': 4, '硕士': 3, '博士': 4}.get(level, 4)
        grad_year = g + years
        for m in re.finditer(r'(20\d{2})\s*级', text):
            if int(m.group(1)) == g:
                score += 12; extra.append({'kind': 'profile', 'text': f'{g}级', 'delta': 12}); break
        else:
            if re.search(r'20\d{2}\s*级', text):
                score -= 6; extra.append({'kind': 'profile', 'text': '其他年级', 'delta': -6})
        for m in re.finditer(r'(20\d{2})\s*届', text):
            if int(m.group(1)) == grad_year:
                score += 12; extra.append({'kind': 'profile', 'text': f'{grad_year}届毕业生', 'delta': 12}); break
        else:
            if re.search(r'20\d{2}\s*届', text):
                score -= 8; extra.append({'kind': 'profile', 'text': '非本届毕业生', 'delta': -8})

    campus = profile.get('campus') or ''
    if campus in CAMPUSES:
        mine = any(k in text for k in CAMPUSES[campus])
        other = any(k in text for c, ks in CAMPUSES.items() if c != campus for k in ks)
        if mine:
            score += 8; extra.append({'kind': 'profile', 'text': f'{campus}校区', 'delta': 8})
        elif other:
            score -= 10; extra.append({'kind': 'profile', 'text': '其他校区', 'delta': -10})

    college = (profile.get('college') or '').strip()
    if len(college) >= 2 and college in text:
        score += 10; extra.append({'kind': 'profile', 'text': college, 'delta': 10})
    hit = next((w for w in profile.get('interests') or [] if len(w) >= 2 and w in text), '')
    if hit:  # 个人兴趣（“我的”页面填写），如“民族学”“考古”
        score += 8; extra.append({'kind': 'profile', 'text': f'兴趣：{hit}', 'delta': 8})
    return score, extra  # 由调用方统一封顶并记录


# ---------- 截止时间与活动时间 ----------
CN_DATE = r'(?:(20\d{2})\s*年\s*)?(\d{1,2})\s*月\s*(\d{1,2})\s*[日号]'
ISO_DATE = r'(20\d{2})[-/.](\d{1,2})[-/.](\d{1,2})'
DEADLINE_PATTERNS = [
    re.compile(r'(?:截止|截至)(?:时间|日期)?(?:为|是|到|至)?[：:\s]*' + CN_DATE),
    re.compile(CN_DATE + r'\s*(?:\d{1,2}[:：]\d{2}\s*)?(?:前|之前|以前|截止|截至)'),
    re.compile(r'(?:报名|申报|提交|申请|注册|确认)(?:时间|日期|截止)?[：:\s]*[^。；;\n]{0,30}?(?:至|到|—|-|~)\s*' + CN_DATE),
    re.compile(r'(?:截止|截至)(?:时间|日期)?(?:为|是|到|至)?[：:\s]*' + ISO_DATE),
]
EVENT_PATTERNS = [
    re.compile(r'(?:时间|日期)[：:\s]*' + CN_DATE),
    re.compile(r'(?:于|定于|将于)\s*' + CN_DATE),
]


def _resolve(y: str | None, m: str, d: str, anchor: date) -> date | None:
    try:
        year = int(y) if y else anchor.year
        value = date(year, int(m), int(d))
    except ValueError:
        return None
    if not y and value < anchor - timedelta(days=45):
        value = date(year + 1, int(m), int(d))  # 12 月发的通知写“1 月 5 日前”
    return value


def find_times(text: str, published: str) -> dict:
    """从标题+正文里找截止日期、活动日期。找不到就返回空字符串。"""
    try:
        anchor = date.fromisoformat(published) if published else date.today()
    except ValueError:
        anchor = date.today()
    out = {'deadline': '', 'event_at': ''}
    for pattern in DEADLINE_PATTERNS:
        m = pattern.search(text)
        if m:
            value = _resolve(*m.groups()[-3:], anchor)
            if value and value >= anchor - timedelta(days=1):
                out['deadline'] = value.isoformat()
                text = text[:m.start()] + ' ' + text[m.end():]  # 截止日期不再当作活动日期
                break
    for pattern in EVENT_PATTERNS:
        m = pattern.search(text)
        if m:
            value = _resolve(*m.groups()[-3:], anchor)
            if value and value >= anchor - timedelta(days=1):
                out['event_at'] = value.isoformat()
                break
    return out
