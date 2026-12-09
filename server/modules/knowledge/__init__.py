"""校园问答知识库：把抓到的通知正文和管理员上传的文档（学生手册、管理办法等）切块建索引，
回答“奖学金申请条件是什么”“补考什么时候报名”这类问题时检索原文段落并给出出处。

- 检索：中文按字的二元组（bigram）+ 英文/数字词做 BM25，不依赖分词库，几百到几千段毫秒级；
- 索引来源：订阅 notices.new（新通知）与 notices.indexable（启动回放），上传文档走接口；
- 有模型时由智能体把段落交给模型组织答案；没模型时直接返回最相关的原文段落（抽取式回答）。
"""
from __future__ import annotations

import io
import math
import re
import secrets
import zipfile
from collections import Counter
from datetime import datetime, timezone

from fastapi import APIRouter, File, HTTPException, Request, UploadFile

from server.kernel import db
from server.kernel.module import AgentTool, Kernel, Module

router = APIRouter(prefix='/api/knowledge')
CHUNK = 320
MAX_UPLOAD = 10 * 1024 * 1024
STOP = set('的了和与及或是在对于为把被将从等之其该这那有个们吗呢吧啊么什怎如何哪')
_index: dict | None = None  # 惰性构建的内存索引，写入后置空


def init() -> None:
    with db.connect() as c:
        c.executescript('''
        CREATE TABLE IF NOT EXISTS kb_docs(id TEXT PRIMARY KEY, title TEXT, kind TEXT, url TEXT DEFAULT '', ref TEXT DEFAULT '',
          published TEXT DEFAULT '', chunks INTEGER DEFAULT 0, created TEXT);
        CREATE UNIQUE INDEX IF NOT EXISTS kb_docs_ref ON kb_docs(ref) WHERE ref<>'';
        CREATE TABLE IF NOT EXISTS kb_chunks(id INTEGER PRIMARY KEY AUTOINCREMENT, doc_id TEXT REFERENCES kb_docs(id) ON DELETE CASCADE,
          idx INTEGER, text TEXT);
        ''')
        if 'restricted' not in {r[1] for r in c.execute('PRAGMA table_info(kb_docs)')}:
            # 1 = 信息门户里登录才能看的通知：照样收录，但只有绑定了校园账号的同学检索时才会用到
            c.execute('ALTER TABLE kb_docs ADD COLUMN restricted INTEGER DEFAULT 0')


def tokens(text: str) -> list[str]:
    text = text.lower()
    out = re.findall(r'[a-z0-9]{2,}', text)
    for run in re.findall(r'[一-鿿]+', text):
        chars = [c for c in run if c not in STOP] if len(run) > 2 else list(run)
        out += [a + b for a, b in zip(chars, chars[1:])] or chars
    return out


def chunk(text: str, size: int = CHUNK) -> list[str]:
    """按句切，再拼成约 size 字的段，相邻段重叠一句，避免答案被切断。"""
    sentences = [s for s in re.split(r'(?<=[。！？；\n])', re.sub(r'[ \t　]+', ' ', text)) if s.strip()]
    out, cur = [], ''
    for s in sentences:
        if len(cur) + len(s) > size and cur:
            out.append(cur.strip())
            cur = cur[-60:] if len(cur) > 60 else ''
        cur += s
    if cur.strip():
        out.append(cur.strip())
    return [c for c in out if len(c) >= 12]


def add_doc(title: str, text: str, kind: str, url: str = '', ref: str = '', published: str = '', restricted: bool = False) -> str | None:
    global _index
    parts = chunk(text)
    if not parts:
        return None
    did = secrets.token_hex(8)
    with db.connect() as c:
        if ref and c.execute('SELECT 1 FROM kb_docs WHERE ref=?', (ref,)).fetchone():
            return None
        c.execute('INSERT INTO kb_docs(id, title, kind, url, ref, published, chunks, created, restricted) VALUES(?,?,?,?,?,?,?,?,?)',
                  (did, title[:200], kind, url, ref, published, len(parts), datetime.now(timezone.utc).isoformat(timespec='seconds'),
                   int(restricted)))
        c.executemany('INSERT INTO kb_chunks(doc_id, idx, text) VALUES(?,?,?)', [(did, i, p) for i, p in enumerate(parts)])
    _index = None
    return did


def _build() -> dict:
    with db.connect() as c:
        rows = [dict(r) for r in c.execute('''SELECT k.id, k.text, d.title, d.url, d.kind, d.published, d.id doc_id, d.restricted
                                              FROM kb_chunks k JOIN kb_docs d ON d.id=k.doc_id''')]
    docs = [Counter(tokens(r['title'] + ' ' + r['text'])) for r in rows]
    df: Counter = Counter()
    for d in docs:
        df.update(d.keys())
    lengths = [sum(d.values()) for d in docs]
    return {'rows': rows, 'docs': docs, 'df': df, 'avg': (sum(lengths) / len(lengths)) if lengths else 1, 'len': lengths}


def search(query: str, k: int = 5, campus: bool = False) -> list[dict]:
    """campus=True 表示提问的同学绑定了校园账号，可以用到门户里登录才能看的通知。"""
    global _index
    if _index is None:
        _index = _build()
    ix, q = _index, Counter(tokens(query))
    n = len(ix['rows'])
    if not n or not q:
        return []
    k1, b = 1.5, 0.75
    scored = []
    for i, d in enumerate(ix['docs']):
        s = 0.0
        for t in q:
            f = d.get(t)
            if not f:
                continue
            idf = math.log(1 + (n - ix['df'][t] + .5) / (ix['df'][t] + .5))
            s += idf * f * (k1 + 1) / (f + k1 * (1 - b + b * ix['len'][i] / ix['avg']))
        if s > 0:
            scored.append((s, i))
    scored.sort(reverse=True)
    out, per_doc = [], Counter()
    for s, i in scored:
        r = ix['rows'][i]
        if r.get('restricted') and not campus:
            continue
        if per_doc[r['doc_id']] >= 2:  # 同一文档最多两段，答案来源更多样
            continue
        per_doc[r['doc_id']] += 1
        out.append({'title': r['title'], 'text': r['text'], 'url': r['url'], 'kind': r['kind'], 'published': r['published'],
                    'doc_id': r['doc_id'], 'score': round(s, 2)})
        if len(out) >= k:
            break
    return out


def extract_text(name: str, data: bytes) -> str:
    low = name.lower()
    if low.endswith(('.txt', '.md')):
        for enc in ('utf-8', 'gb18030'):
            try:
                return data.decode(enc)
            except UnicodeDecodeError:
                continue
        raise HTTPException(400, '文本编码无法识别，请另存为 UTF-8')
    if low.endswith('.pdf'):
        import pymupdf
        with pymupdf.open(stream=data, filetype='pdf') as pdf:
            return '\n'.join(page.get_text() for page in pdf)
    if low.endswith('.docx'):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            xml = z.read('word/document.xml').decode('utf-8', 'replace')
        xml = re.sub(r'</w:p>', '\n', xml)
        return re.sub(r'<[^>]+>', '', xml)
    raise HTTPException(400, '支持 .txt / .md / .pdf / .docx')


# ---------- 事件 ----------
async def on_notices(payload: dict) -> None:
    for n in payload.get('notices') or []:
        body = (n.get('content') or n.get('summary') or '').strip()
        if n.get('audience') == 'staff' or len(body) < 40:
            continue  # 教职工通知和没有正文的（公众号链接等）不进问答库
        add_doc(n['title'], n['title'] + '。' + body, 'notice', n.get('url', ''), ref='notice:' + n['id'],
                published=n.get('published', ''), restricted=bool(n.get('restricted')))


# ---------- 接口 ----------
@router.get('/docs')
async def docs():
    with db.connect() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM kb_docs WHERE kind='upload' ORDER BY created DESC")]
        stats = dict(c.execute("SELECT kind, COUNT(*) FROM kb_docs GROUP BY kind").fetchall())
        chunks = c.execute('SELECT COUNT(*) FROM kb_chunks').fetchone()[0]
        portal = c.execute("SELECT COUNT(*) FROM kb_docs WHERE kind='notice' AND restricted=1").fetchone()[0]
    return {'docs': rows, 'stats': {'notices': stats.get('notice', 0), 'portal': portal, 'uploads': stats.get('upload', 0), 'chunks': chunks}}


@router.post('/docs')
async def upload(request: Request, file: UploadFile = File(...)):
    if not request.state.user.get('admin'):
        raise HTTPException(403, '只有管理员可以上传知识库文档')
    data = await file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(400, '文件超过 10 MB')
    text = extract_text(file.filename or '', data)
    title = re.sub(r'\.(txt|md|pdf|docx)$', '', file.filename or '文档', flags=re.I)
    did = add_doc(title, text, 'upload')
    if not did:
        raise HTTPException(400, '没有提取到文字（扫描版 PDF 需要先做文字识别）')
    return {'id': did, 'title': title}


@router.delete('/docs/{doc_id}')
async def delete(request: Request, doc_id: str):
    global _index
    if not request.state.user.get('admin'):
        raise HTTPException(403, '只有管理员可以删除')
    with db.connect() as c:
        if not c.execute("DELETE FROM kb_docs WHERE id=? AND kind='upload'", (doc_id,)).rowcount:
            raise HTTPException(404, '文档不存在')
    _index = None
    return {'ok': True}


@router.get('/search')
async def search_api(request: Request, q: str, k: int = 5):
    return {'results': search(q[:100], min(k, 10), campus=bool(request.state.user.get('campus')))}


async def tool_search(user: dict, query: str, k: int = 5) -> dict:
    hits = search(query, min(int(k), 8), campus=bool(user.get('campus')))
    return {'passages': [{key: r[key] for key in ('title', 'text', 'url', 'kind', 'published', 'score')} for r in hits]}


async def startup(kernel: Kernel):
    init()
    kernel.bus.subscribe('notices.new', on_notices)
    kernel.bus.subscribe('notices.indexable', on_notices)
    await kernel.bus.publish('knowledge.ready', {})  # 请求通知模块回放已有通知（已建索引的会被跳过）


def create() -> Module:
    return Module(
        id='knowledge', name='问答知识库', icon='library', order=35,
        description='通知正文（含信息门户通知，仅绑定校园账号的同学可检索）和学生手册等文档切块建索引，问答时检索原文段落并注明出处。',
        router=router, startup=startup,
        tools=[AgentTool('search_knowledge', '在校园知识库（学校官网通知正文、学生手册、管理办法等）中检索与问题最相关的原文段落，用于回答政策、条件、流程、时间类问题。',
                         {'type': 'object', 'properties': {'query': {'type': 'string', 'description': '问题或关键词'},
                                                           'k': {'type': 'integer', 'description': '返回段落数，默认 5'}},
                          'required': ['query']}, tool_search)])
