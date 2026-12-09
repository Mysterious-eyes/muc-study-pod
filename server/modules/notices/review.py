"""大模型复核：抓取流水线的最后一道过滤器（可选）。

规则引擎（classify.py）先打出可解释的基础分；落在“拿不准”区间的通知，再批量交给大模型看一眼：
模型给出“对在校学生的价值” 0–100、面向对象（student / staff / mixed）和一句理由。
查询时把模型意见作为一条单独的加减分写进明细（store._decorate），课堂上可以逐条讲清楚：

    复核修正 = (模型分 − 规则基础分) × 0.6，限制在 ±25 分以内

所以规则仍然决定大局，模型只在规则把握不大的地方纠偏，并且每次纠偏都有理由可看。
没有配置大模型时这一步直接跳过，平台照常只用规则。
"""
from __future__ import annotations

import json
import logging
import re
from datetime import date, datetime, timedelta, timezone

from server.kernel import db
from server.kernel.llm import LLMError

from .sources import BY_ID

log = logging.getLogger('studypod.notices.review')
BAND = (30, 75)        # 规则分落在这个区间才复核（太高、太低的规则已经很有把握）
WEIGHT = 0.6           # 模型意见的权重
LIMIT = 25             # 单条最多修正的分数
BATCH = 8              # 每次请求复核几条
MAX_BATCHES = 5        # 每轮最多请求几次（控制费用）
RECENT_DAYS = 90
SYSTEM = ('你在帮中央民族大学的学生筛选学校发布的通知。请判断每条通知对在校学生（本科生、研究生）的价值。\n'
          '- 学生能参加或需要办理的事情价值高：考试、选课、奖助、竞赛、讲座、论坛、学术活动、就业实习、交流、文体活动、生活服务。\n'
          '- 民大是民族院校，民族学、人类学、考古、民族语言文学、艺术等学术讲座和论坛对学生同样有价值。\n'
          '- 面向教职工或院系的行政事务价值低：采购招标、人事招聘、职称、财务报销、个税、科研项目申报与结项、教学管理与评奖、排课。\n'
          '只输出 JSON，不要解释：{"items":[{"i":序号,"value":0到100的整数,"audience":"student|staff|mixed","reason":"不超过20字的理由"}]}')


def init() -> None:
    with db.connect() as c:
        cols = {r[1] for r in c.execute('PRAGMA table_info(notices)')}
        for name, ddl in (('llm_score', 'INTEGER'), ('llm_audience', "TEXT DEFAULT ''"), ('llm_reason', "TEXT DEFAULT ''"),
                          ('llm_model', "TEXT DEFAULT ''"), ('llm_at', "TEXT DEFAULT ''")):
            if name not in cols:
                c.execute(f'ALTER TABLE notices ADD COLUMN {name} {ddl}')


def adjustment(base_score: int, llm_score: int | None) -> int:
    if llm_score is None:
        return 0
    return max(-LIMIT, min(LIMIT, round((llm_score - base_score) * WEIGHT)))


def pending(limit: int) -> list[dict]:
    """待复核：还没复核过、规则分在拿不准区间、近 90 天的通知，新的优先。"""
    since = (date.today() - timedelta(days=RECENT_DAYS)).isoformat()
    with db.connect() as c:
        return [dict(r) for r in c.execute(
            """SELECT id, source, title, summary, content, dept, base_score FROM notices
               WHERE (llm_at IS NULL OR llm_at='') AND base_score BETWEEN ? AND ?
                 AND COALESCE(NULLIF(published,''), substr(first_seen,1,10)) >= ?
               ORDER BY COALESCE(NULLIF(published,''), substr(first_seen,1,10)) DESC LIMIT ?""",
            (BAND[0], BAND[1], since, limit))]


def _prompt(rows: list[dict]) -> str:
    parts = []
    for i, r in enumerate(rows, 1):
        src = BY_ID.get(r['source'], {}).get('name', r['source'])
        body = re.sub(r'\s+', ' ', (r.get('content') or r.get('summary') or ''))[:220]
        parts.append(f'[{i}] 标题：{r["title"]}\n来源：{src}' + (f'；发布单位：{r["dept"]}' if r.get('dept') else '') +
                     (f'\n正文开头：{body}' if body else '\n正文：（只有标题，可能是公众号链接）'))
    return '\n\n'.join(parts)


def parse(text: str, count: int) -> dict[int, dict]:
    """从模型回复里取出 JSON（容忍 ```json 代码块和前后废话）。"""
    m = re.search(r'\{[\s\S]*\}', text or '')
    if not m:
        raise ValueError('模型没有返回 JSON')
    data = json.loads(m.group())
    out = {}
    for item in data.get('items') or []:
        try:
            i, value = int(item.get('i')), int(round(float(item.get('value'))))
        except (TypeError, ValueError):
            continue
        if 1 <= i <= count and 0 <= value <= 100:
            aud = item.get('audience') if item.get('audience') in ('student', 'staff', 'mixed') else 'mixed'
            out[i] = {'value': value, 'audience': aud, 'reason': str(item.get('reason') or '')[:40]}
    return out


async def run(llm, limit: int = BATCH * MAX_BATCHES) -> dict:
    """复核一批通知，返回 {reviewed, failed}。没有配置模型时什么也不做。"""
    if not llm or not llm.available:
        return {'reviewed': 0, 'skipped': '未配置大模型'}
    rows = pending(limit)
    reviewed = failed = 0
    for start in range(0, len(rows), BATCH):
        batch = rows[start:start + BATCH]
        try:
            msg = await llm.chat([{'role': 'system', 'content': SYSTEM}, {'role': 'user', 'content': _prompt(batch)}],
                                 max_tokens=120 + 60 * len(batch), temperature=0)
            verdicts = parse(msg.get('content') or '', len(batch))
        except (LLMError, ValueError) as exc:
            log.warning('大模型复核失败：%s', exc)
            failed += len(batch)
            break  # 模型不可用就停下，下一轮再试
        stamp = datetime.now(timezone.utc).isoformat(timespec='seconds')
        with db.connect() as c:
            for i, r in enumerate(batch, 1):
                v = verdicts.get(i)
                if v:
                    c.execute('UPDATE notices SET llm_score=?, llm_audience=?, llm_reason=?, llm_model=?, llm_at=? WHERE id=?',
                              (v['value'], v['audience'], v['reason'], llm.model, stamp, r['id']))
                    reviewed += 1
                else:
                    failed += 1
    return {'reviewed': reviewed, 'failed': failed}


def stats() -> dict:
    with db.connect() as c:
        reviewed = c.execute("SELECT COUNT(*) FROM notices WHERE llm_at<>''").fetchone()[0]
        waiting = len(pending(10_000))
    return {'reviewed': reviewed, 'pending': waiting, 'band': list(BAND), 'weight': WEIGHT, 'limit': LIMIT}
