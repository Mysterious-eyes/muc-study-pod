"""信息门户（my.muc.edu.cn）通知栏：办公、教学、科研、学工通知，公示公告，就业信息。

这些栏目要登录统一身份认证才能看，所以借一位已绑定校园账号同学的会话来读（内核 campus 服务）。
门户的列表接口直接带正文（HTML）、发布单位和发送范围，所以每栏一次请求就够，不必逐条打开详情。
入库时标记 restricted=1：只给绑定了校园账号的同学看，也不进入所有人共享的问答知识库。
"""
from __future__ import annotations

import re

from .extract import clean

PORTAL = 'https://my.muc.edu.cn'
LIST_API = PORTAL + '/comsys-portal-notice-web/getNoticeByPage'
PAGE_SIZE = 20


def detail_url(type_id: int, notice_id) -> str:
    return f'{PORTAL}/#/print?type={type_id}&notice_id={notice_id}&show_type=1'


def list_form(type_id: int, page_size: int = PAGE_SIZE) -> dict:
    """与门户前端 getNoticeByPage 的表单一致。"""
    return {'currentPage': 1, 'pageSize': page_size, 'searchValue': '', 'state': '', 'is_add': '0', 'totalCounts': 0,
            'total': -1, 'select_all': 'false', 'select_notice': '', 'type': str(type_id), 'searchDepartment': '',
            'start_date': '', 'end_date': ''}


def to_item(row: dict, type_id: int) -> dict | None:
    title = clean(str(row.get('notice_title') or ''))
    if not title or row.get('notice_id') is None:
        return None
    external = int(row.get('notice_source') or 0) == 1 and str(row.get('notice_link') or '').startswith('http')
    content = '' if external else clean(str(row.get('notice_content') or ''))[:20000]
    published = str(row.get('notice_release_time') or row.get('notice_create_time') or '')[:10]
    if not re.fullmatch(r'20\d{2}-\d{2}-\d{2}', published):
        published = ''
    return {
        'title': title, 'url': row['notice_link'] if external else detail_url(type_id, row['notice_id']),
        'published': published, 'summary': content[:160], 'content': content, 'attachments': [],
        'pinned': int(row.get('notice_stick') or 0), 'detail': 1,
        'dept': clean(str(row.get('organization_name') or ''))[:40], 'restricted': 1,
    }


def parse_list(data: dict, type_id: int) -> list[dict]:
    if not isinstance(data, dict) or not data.get('state'):
        raise ValueError('门户返回异常：' + str((data or {}).get('msg') or '未知错误')[:60])
    rows = ((data.get('datas') or {}).get('tables')) or []
    return [i for i in (to_item(r, type_id) for r in rows) if i]


async def fetch(session, sources: list[dict]) -> dict[str, list[dict]]:
    """session 是 campus.Session；返回 {source_id: [item]}。"""
    await session.sso(PORTAL + '/user/simpleSSOLogin')  # 刷新门户会话（统一认证还有效时无感跳转）
    out: dict[str, list[dict]] = {}
    for src in sources:
        r = await session.sso(LIST_API, method='POST', data=list_form(src['portal_type']),
                              headers={'X-Requested-With': 'XMLHttpRequest'})
        out[src['id']] = parse_list(r.json(), src['portal_type'])
    return out
