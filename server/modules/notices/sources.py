"""通知来源配置。新增一个部门网站只需加一行，不用写代码。

字段说明
- id / name / dept：来源标识、显示名、所属部门
- url：列表页地址
- marker：只解析页面中的某一块（就业网首页多个 tab 共存）
- audience：来源先验——undergrad 本科、graduate 研究生、student 全体学生、mixed 混合
- prior：来源先验分，加到基础分上；学校主站通知公告大多是采购/人事，所以为负
- pages：首次抓取时向后翻几页（之后只看第一页的新增）
- title_prefix：列表标题只有公司名等情况时补一个前缀
- default_tag：标题里没有分类关键词时用的默认分类

这些地址均于 2026-12 实测可访问。

PORTAL_SOURCES 是信息门户 my.muc.edu.cn 登录后才能看到的通知栏（portal_type 为门户内部栏目号），
由已绑定校园账号的同学的会话读取，见 portal.py；不在公开抓取流水线里。
"""

SOURCES: list[dict] = [
    dict(id='jw-tzgg', name='教务处 · 通知公告', dept='教务处', url='https://jw.muc.edu.cn/tzgg.htm', audience='undergrad', prior=18, pages=2),
    dict(id='jw-jwdt', name='教务处 · 教务动态', dept='教务处', url='https://jw.muc.edu.cn/jwdt.htm', audience='undergrad', prior=10, pages=1),
    dict(id='grs-pygz', name='研究生院 · 培养工作', dept='研究生院', url='https://grs.muc.edu.cn/pygz.htm', audience='graduate', prior=14, pages=1),
    dict(id='grs-xj', name='研究生院 · 学籍工作', dept='研究生院', url='https://grs.muc.edu.cn/xj_xs_gz.htm', audience='graduate', prior=16, pages=1),
    dict(id='grs-xw', name='研究生院 · 学位工作', dept='研究生院', url='https://grs.muc.edu.cn/xwgz.htm', audience='graduate', prior=16, pages=1),
    dict(id='career-tzgg', name='就业网 · 通知公告', dept='招生就业处', url='https://career.muc.edu.cn/', marker='id="tabs-29"', audience='student', prior=14, pages=1, default_tag='就业实习'),
    dict(id='career-sx', name='就业网 · 实习信息', dept='招生就业处', url='https://career.muc.edu.cn/', marker='id="tabs-11"', audience='student', prior=12, pages=1, title_prefix='实习招聘 · ', default_tag='就业实习'),
    dict(id='career-xd', name='就业网 · 选调与人才引进', dept='招生就业处', url='https://career.muc.edu.cn/', marker='id="tabs-10"', audience='student', prior=10, pages=1, default_tag='就业实习'),
    dict(id='oir-lxjw', name='国际合作处 · 留学境外项目', dept='国际合作处', url='https://oir.muc.edu.cn/lxjw/xmlb.htm', audience='student', prior=14, pages=1, default_tag='交流留学'),
    dict(id='met-tzgg', name='信息化处 · 通知公告', dept='信息化建设管理处', url='https://met.muc.edu.cn/tzgg1/tzgg.htm', audience='mixed', prior=0, pages=1),
    dict(id='muc-tzgg', name='学校 · 通知公告', dept='学校', url='https://www.muc.edu.cn/tzgg.htm', audience='mixed', prior=-12, pages=3),
]

PORTAL_SOURCES: list[dict] = [
    dict(id='portal-6', name='信息门户 · 教学通知', dept='信息门户', url='https://my.muc.edu.cn/', audience='mixed', prior=6, portal_type=6),
    dict(id='portal-32', name='信息门户 · 学工通知', dept='信息门户', url='https://my.muc.edu.cn/', audience='student', prior=14, portal_type=32),
    dict(id='portal-5', name='信息门户 · 办公通知', dept='信息门户', url='https://my.muc.edu.cn/', audience='mixed', prior=-8, portal_type=5),
    dict(id='portal-8', name='信息门户 · 科研通知', dept='信息门户', url='https://my.muc.edu.cn/', audience='mixed', prior=-4, portal_type=8),
    dict(id='portal-11', name='信息门户 · 公示公告', dept='信息门户', url='https://my.muc.edu.cn/', audience='mixed', prior=-6, portal_type=11),
    dict(id='portal-10', name='信息门户 · 就业信息', dept='信息门户', url='https://my.muc.edu.cn/', audience='student', prior=10, portal_type=10, default_tag='就业实习'),
]
for _s in PORTAL_SOURCES:
    _s.update(pages=1, restricted=True)

BY_ID = {s['id']: s for s in SOURCES + PORTAL_SOURCES}

# 只放实测可打开的官方入口，供智能体回答“去哪儿办”时引用，不编造地址和电话。
OFFICIAL_LINKS = [
    dict(name='学校主页', url='https://www.muc.edu.cn/'),
    dict(name='信息门户（需统一身份认证）', url='https://my.muc.edu.cn/'),
    dict(name='校园网自助服务（网费）', url='https://move.muc.edu.cn/srun/wap/srun/index'),
    dict(name='研究生教育管理系统', url='https://yjsy.muc.edu.cn/'),
    dict(name='教务处', url='https://jw.muc.edu.cn/'),
    dict(name='研究生院', url='https://grs.muc.edu.cn/'),
    dict(name='学生就业服务信息网', url='https://career.muc.edu.cn/'),
    dict(name='国际合作处', url='https://oir.muc.edu.cn/'),
    dict(name='信息化建设管理处', url='https://met.muc.edu.cn/'),
    dict(name='图书馆', url='https://lib.muc.edu.cn/'),
    dict(name='民大新闻网', url='https://news.muc.edu.cn/'),
]
