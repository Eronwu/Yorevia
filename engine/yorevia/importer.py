"""Streaming, resumable-by-rescan indexing of a single read-only source."""
from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import stat
import sqlite3
from time import monotonic
from uuid import uuid4

from .media import extract, hash_file, is_placeholder, media_kind

BATCH_SIZE = 64
MAX_DETAILS = 100
SKIP_DIRS = {'node_modules', '__pycache__'}


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def is_library(path: Path):
    # Never index a restored vault or copies of its private thumbnails as originals.
    return ((path/'vault.sqlite').exists() and (path/'vault.json').exists()) or (
        (path/'library.sqlite').exists() and (path/'manifest.json').exists())


def candidates(root: Path, vault: Path, cancelled, on_error):
    """Keep only the open directories on the current path, even in a very wide tree."""
    stack = []
    try:
        stack.append(os.scandir(root))
        while stack and not cancelled():
            try:
                item = next(stack[-1])
            except StopIteration:
                stack.pop().close()
                continue
            except OSError as exc:
                on_error(exc)
                stack.pop().close()
                continue
            try:
                if item.is_symlink():
                    continue
                if item.is_dir(follow_symlinks=False):
                    if item.name.startswith('.') or item.name in SKIP_DIRS:
                        continue
                    folder = Path(item.path)
                    if folder == vault or folder.is_junction():
                        continue
                    if is_placeholder(item.stat(follow_symlinks=False)):
                        on_error('已跳过仅在云端的子目录。')
                        continue
                    if is_library(folder):
                        continue
                    stack.append(os.scandir(folder))
                elif item.is_file(follow_symlinks=False):
                    path = Path(item.path)
                    if media_kind(path):
                        yield path
            except OSError as exc:
                on_error(exc)
    finally:
        for directory in stack:
            directory.close()


def _signature(st):
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns


def _commit(db, source_id, token, batch, report, status):
    # Hashing and decoding are intentionally outside this short write transaction.
    # A crash leaves either the previous checkpoint or a whole new one.
    with db:
        db.executemany('''INSERT INTO assets(id,kind,title,captured_at,date_source,width,height,latitude,
                           longitude,thumb,note_text,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)''',
                       batch['assets'].values())
        db.executemany('''INSERT INTO locations(source_id,relative_path,asset_id,size,mtime_ns,available,scan_id)
                       VALUES(?,?,?,?,?,1,?) ON CONFLICT(source_id,relative_path) DO UPDATE SET
                       asset_id=excluded.asset_id,size=excluded.size,mtime_ns=excluded.mtime_ns,
                       available=1,scan_id=excluded.scan_id''', batch['new'])
        db.executemany('UPDATE locations SET available=1,scan_id=? WHERE source_id=? AND relative_path=?',
                       batch['unchanged'])
        db.executemany('UPDATE locations SET scan_id=? WHERE source_id=? AND relative_path=?', batch['held'])
        if status == 'done' and not report['walk_error_count']:
            db.execute('UPDATE locations SET available=0 WHERE source_id=? AND scan_id<>?', (source_id, token))
        db.execute('''INSERT INTO scan_reports(source_id,status,updated_at,report) VALUES(?,?,?,?)
                      ON CONFLICT(source_id) DO UPDATE SET status=excluded.status,
                      updated_at=excluded.updated_at,report=excluded.report''',
                   (source_id, status, timestamp(), json.dumps(report, ensure_ascii=True)))
    for rows in batch.values():
        rows.clear()


def scan_source(vault, source_id: str, progress, cancelled, force: bool):
    started = monotonic()
    token = uuid4().hex
    batch = {'assets': {}, 'new': [], 'unchanged': [], 'held': []}
    report = dict(source_id=source_id, processed=0, added=0, reused=0, unchanged=0, duplicates=0,
                  placeholders=0, error_count=0, walk_error_count=0, errors=[], walk_errors=[],
                  cancelled=False, force=force, elapsed_ms=0)

    def walk_error(exc):
        report['walk_error_count'] += 1
        if len(report['walk_errors']) < 10:
            report['walk_errors'].append(str(exc)[:400])

    def checkpoint(db, status):
        report['elapsed_ms'] = int((monotonic()-started)*1000)
        _commit(db, source_id, token, batch, report, status)

    with vault.db() as db:
        source = db.execute('SELECT * FROM sources WHERE id=?', (source_id,)).fetchone()
        if not source:
            raise ValueError('资料来源不存在')
        if db.execute('SELECT 1 FROM detached_sources WHERE source_id=?', (source_id,)).fetchone():
            raise ValueError('请先重新连接原始资料目录。')
        root = Path(source['root'])
        if not root.is_dir() or root.resolve() != root:
            raise ValueError('来源目录不在线；原有索引保留，不会将离线磁盘误判为文件删除。')
        if root == vault.root or root.is_relative_to(vault.root) or is_library(root):
            raise ValueError('请选原始资料目录，不能选资料库或其子目录。')
        anchor = root.stat()
        checkpoint(db, 'running')
        last_commit = monotonic()
        last_name = ''
        with closing(candidates(root, vault.root, cancelled, walk_error)) as paths:
            for path in paths:
                relative = path.relative_to(root).as_posix()
                last_name = path.name.encode('utf-8','replace').decode()
                large_note = False
                try:
                    before = path.stat(follow_symlinks=False)
                    if not stat.S_ISREG(before.st_mode):
                        raise ValueError('请选择普通文件。')
                    relative.encode('utf-8')
                    if is_placeholder(before):
                        report['placeholders'] += 1
                        batch['held'].append((token, source_id, relative))
                    else:
                        previous = None if force else db.execute(
                            'SELECT size,mtime_ns FROM locations WHERE source_id=? AND relative_path=?',
                            (source_id, relative)).fetchone()
                        if previous and tuple(previous) == (before.st_size, before.st_mtime_ns):
                            report['unchanged'] += 1
                            report['reused'] += 1
                            batch['unchanged'].append((token, source_id, relative))
                        else:
                            asset = hash_file(path, cancelled)
                            new = asset not in batch['assets'] and not db.execute(
                                'SELECT 1 FROM assets WHERE id=?', (asset,)).fetchone()
                            if new:
                                kind = media_kind(path)
                                data = extract(path, kind, vault.root/'thumbs'/f'{asset}.jpg')
                                large_note = len(data['note_text']) > 32_768
                            if _signature(before) != _signature(path.stat(follow_symlinks=False)):
                                raise ValueError('扫描时文件正在改变，请完成复制后重新扫描')
                            if new:
                                batch['assets'][asset] = (
                                    asset, kind, path.stem, data['captured_at'], data['date_source'],
                                    data['width'], data['height'], data['latitude'], data['longitude'],
                                    data['thumb'], data['note_text'], timestamp())
                                report['added'] += 1
                            else:
                                report['reused'] += 1
                                report['duplicates'] += 1
                            batch['new'].append((source_id, relative, asset, before.st_size, before.st_mtime_ns, token))
                except InterruptedError:
                    report['cancelled'] = True
                    break
                except (sqlite3.Error, MemoryError):
                    raise
                except Exception as exc:  # Codec failures are local to the current file.
                    report['error_count'] += 1
                    if len(report['errors']) < MAX_DETAILS:
                        report['errors'].append({'file': relative[:600], 'message': str(exc)[:300]})
                    # Preserve an old reference on a bad/incomplete copy, including
                    # non-UTF-8 filenames which cannot be bound to a SQLite TEXT.
                    try:
                        relative.encode('utf-8')
                    except UnicodeError:
                        walk_error(exc)
                    else:
                        batch['held'].append((token, source_id, relative))
                report['processed'] += 1
                if large_note or report['processed'] % BATCH_SIZE == 0 or monotonic()-last_commit > .65:
                    checkpoint(db, 'running')
                    last_commit = monotonic()
                # A streaming walk has no honest denominator before it is finished.
                progress(report['processed'], 0, last_name)
        report['cancelled'] = report['cancelled'] or cancelled()
        try:
            if not os.path.samestat(anchor, root.stat()):
                walk_error('来源目录已变化，请重新扫描。')
        except OSError as exc:
            walk_error(exc)
        status = 'cancelled' if report['cancelled'] else 'done'
        checkpoint(db, status)
        if status == 'done':
            progress(report['processed'], report['processed'], last_name)
        return report
