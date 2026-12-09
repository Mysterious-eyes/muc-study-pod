"""论文模块的数据存储管理（管理后台用，只有管理员能调）。

每个同学的论文数据在 data/papernest/accounts/h-<用户id>/ 下（数据库 + 下载的 PDF）。管理员可以：
- 看每个人占了多少空间、收藏了多少论文、写了多少笔记（只看数量，不读内容）；
- 把某个人的数据导出成压缩包，或把所有人的数据备份到服务器的 data/backups/；
- 清空某个人的论文数据（例如账号注销、数据损坏后让他重新开始）。
具体怎么读写由 PaperNest 的嵌入接口（storage / export_space / backup_spaces / drop_space）负责，这里只做权限和文件管理。
"""
from __future__ import annotations

import asyncio
import os
import re
import shutil
import tempfile
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from server.kernel import auth

SPACE = re.compile(r'h-[A-Za-z0-9_-]{1,48}')
BACKUP = re.compile(r'papernest-\d{8}-\d{6}\.zip')


def build(pn, backups_dir: Path) -> APIRouter:
    router = APIRouter(prefix='/api/papers/admin')
    lock = asyncio.Lock()  # 同一时间只做一次备份/导出，免得把磁盘读写占满

    def backups() -> list[dict]:
        if not backups_dir.exists():
            return []
        rows = [{'name': f.name, 'bytes': f.stat().st_size,
                 'created': datetime.fromtimestamp(f.stat().st_mtime).astimezone().isoformat(timespec='seconds')}
                for f in backups_dir.iterdir() if f.is_file() and BACKUP.fullmatch(f.name)]
        return sorted(rows, key=lambda r: r['name'], reverse=True)

    def space(value: str) -> str:
        if not SPACE.fullmatch(value):
            raise HTTPException(404, '没有这个用户空间')
        return value

    def backup_file(name: str) -> Path:
        path = backups_dir / name
        if not BACKUP.fullmatch(name) or not path.is_file():
            raise HTTPException(404, '没有这个备份')
        return path

    @router.get('/storage')
    async def storage(request: Request):
        auth.require_admin(request)
        rows = {r['space']: r for r in await asyncio.to_thread(pn.storage)}
        total = sum(r['bytes'] for r in rows.values())
        users = []
        for u in auth.users_brief():
            sp = pn.space_of(u['id'])
            r = rows.pop(sp, None)
            users.append({'space': sp, 'user_id': u['id'], 'name': u['name'], 'display': u['display'], 'admin': u['admin'],
                          'has_data': r is not None, **(r or {'bytes': 0})})
        # 账号已经删掉、数据还留着的空间
        users += [{'user_id': '', 'name': '', 'display': '（账号已删除）', 'admin': False, 'has_data': True, **r} for r in rows.values()]
        backups_dir.mkdir(parents=True, exist_ok=True)
        return {'users': users, 'total_bytes': total, 'backups': backups(), 'disk_free': shutil.disk_usage(backups_dir).free}

    @router.get('/storage/{sp}/export')
    async def export(sp: str, request: Request):
        auth.require_admin(request)
        sp = space(sp)
        backups_dir.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(suffix='.zip', dir=backups_dir)
        os.close(fd)
        try:
            async with lock:
                await asyncio.to_thread(pn.export_space, sp, Path(tmp))
        except Exception:
            os.unlink(tmp)
            raise
        name = f'papernest-{sp}-{datetime.now():%Y%m%d}.zip'
        return FileResponse(tmp, filename=name, media_type='application/zip', background=BackgroundTask(os.unlink, tmp))

    @router.delete('/storage/{sp}')
    async def drop(sp: str, request: Request):
        auth.require_admin(request)
        async with lock:
            removed = await asyncio.to_thread(pn.drop_space, space(sp))
        return {'removed': removed}

    @router.post('/backups')
    async def backup(request: Request):
        auth.require_admin(request)
        if lock.locked():
            raise HTTPException(409, '正在备份或导出，请稍后再试')
        backups_dir.mkdir(parents=True, exist_ok=True)
        dest = backups_dir / f'papernest-{datetime.now():%Y%m%d-%H%M%S}.zip'
        part = dest.with_suffix('.part')
        try:
            async with lock:
                result = await asyncio.to_thread(pn.backup_spaces, part)
            part.rename(dest)
        except Exception:
            part.unlink(missing_ok=True)
            raise
        return {**result, 'name': dest.name, 'backups': backups()}

    @router.get('/backups/{name}')
    async def download(name: str, request: Request):
        auth.require_admin(request)
        return FileResponse(backup_file(name), filename=name, media_type='application/zip')

    @router.delete('/backups/{name}')
    async def remove(name: str, request: Request):
        auth.require_admin(request)
        backup_file(name).unlink()
        return {'backups': backups()}

    return router
