"""共享 SQLite。每个模块在 startup 时建自己的表，表名带模块前缀以免冲突。"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

_path: Path | None = None


def configure(path: Path) -> None:
    global _path
    _path = path
    with connect() as c:
        c.execute('PRAGMA journal_mode=WAL')


@contextmanager
def connect():
    if _path is None:
        raise RuntimeError('数据库尚未初始化')
    conn = sqlite3.connect(_path, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys=ON')
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def row(r: sqlite3.Row | None, json_fields: tuple[str, ...] = ()) -> dict | None:
    if r is None:
        return None
    d = dict(r)
    for f in json_fields:
        if f in d and isinstance(d[f], str):
            try:
                d[f] = json.loads(d[f])
            except ValueError:
                d[f] = None
    return d
