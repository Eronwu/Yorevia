"""Local, cancellable snapshots. Restore always builds a separate, closed vault."""
from __future__ import annotations

from contextlib import closing, contextmanager
from datetime import datetime, timezone
import errno
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
import tempfile
from uuid import uuid4

from .media import is_placeholder, media_kind

FORMAT = 'yorevia-backup'
VERSION = 1
BLOCK = 1024 * 1024
BAD_BACKUP = '备份内容不完整或校验失败。请使用完好的备份副本。'
MISSING_ORIGINAL = '原件缺失、已变化或尚未下载。请核对来源后重试，或仅备份资料库。'


def is_backup(folder: Path):
    return (folder/'manifest.json').exists() and (folder/'library.sqlite').exists()


def _stop(cancelled):
    if cancelled():
        raise InterruptedError('已取消')


def _regular(path: Path):
    # No symlinks or directory junctions, including intermediate components.
    info = path.stat(follow_symlinks=False)
    if not stat.S_ISREG(info.st_mode) or is_placeholder(info) or path.resolve(strict=True) != path:
        raise ValueError(BAD_BACKUP)
    return info


def _parts(relative):
    if not isinstance(relative, str) or not relative or '\\' in relative or '\0' in relative or ':' in relative:
        raise ValueError(BAD_BACKUP)
    parts = relative.split('/')
    if any(p in {'', '.', '..'} or p[-1] in ' .' for p in parts):
        raise ValueError(BAD_BACKUP)
    return parts


def _copy_or_hash(path: Path, destination: Path | None, cancelled):
    before = _regular(path)
    digest = hashlib.sha256()
    with path.open('rb') as src:
        if not os.path.samestat(before,os.fstat(src.fileno())):
            raise ValueError(BAD_BACKUP)
        if destination:
            destination.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        out = destination.open('xb') if destination else None
        try:
            while True:
                _stop(cancelled)
                block = src.read(BLOCK)
                if not block:
                    break
                digest.update(block)
                if out:
                    out.write(block)
            if src.tell()!=before.st_size or before.st_mtime_ns!=os.fstat(src.fileno()).st_mtime_ns:
                raise ValueError(BAD_BACKUP)
        finally:
            if out:
                out.close()
    return before.st_size, digest.hexdigest()


def _small(path: Path):
    if _regular(path).st_size > 64*1024:
        raise ValueError(BAD_BACKUP)
    with path.open('rb') as src:
        data = src.read(64*1024+1)
    if len(data)>64*1024:
        raise ValueError(BAD_BACKUP)
    obj=json.loads(data)
    if not isinstance(obj,dict):
        raise ValueError(BAD_BACKUP)
    return obj, hashlib.sha256(data).hexdigest()


def _schema(db):
    return [(kind, name, ' '.join(sql.split())) for kind,name,sql in db.execute(
        """SELECT type,name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'
           ORDER BY type,name""") if sql]


def _validate(db, cancelled):
    db.execute('PRAGMA trusted_schema=OFF')
    with closing(sqlite3.connect(':memory:')) as template:
        template.executescript(Path(__file__).with_name('schema.sql').read_text(encoding='utf-8'))
        # Early 0.3 snapshots predate the additive correction journal.
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='correction_history'").fetchone():
            template.execute('DROP TABLE correction_history')
        for name in ('ix_assets_period','ix_faces_companions'):
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name=?",(name,)).fetchone():
                template.execute(f'DROP INDEX {name}')
        if db.execute('PRAGMA user_version').fetchone()[0]!=1 or _schema(db)!=_schema(template):
            raise ValueError('此备份的数据结构不受当前版本支持。')
    db.set_progress_handler(lambda: int(cancelled()), 10000)
    try:
        if db.execute('PRAGMA integrity_check').fetchone()[0]!='ok' or db.execute('PRAGMA foreign_key_check').fetchone():
            raise ValueError(BAD_BACKUP)
    except sqlite3.OperationalError:
        _stop(cancelled)
        raise
    finally:
        db.set_progress_handler(None,0)


@contextmanager
def _snapshot(path: Path):
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
        db.execute('PRAGMA trusted_schema=OFF')
        db.execute('PRAGMA query_only=ON')
        yield db


def summary(db):
    counts = {key:db.execute(f'SELECT count(*) FROM {table}').fetchone()[0] for key,table in (
        ('assets','assets'),('stories','stories'),('drafts','story_drafts'),('people','people'),
        ('faces','faces'),('relationships','relationships'),('remote','baidu_photos'))}
    counts['previews'] = sum(db.execute(
        f"SELECT count(DISTINCT thumb) FROM {table} WHERE thumb IS NOT NULL AND thumb<>''"
    ).fetchone()[0] for table in ('assets','faces'))
    available,size,offline = db.execute('''SELECT count(*) FILTER(WHERE available=1),
        coalesce(sum(size) FILTER(WHERE available=1),0),count(*) FILTER(WHERE available=0) FROM locations''').fetchone()
    return dict(counts, originals=available, original_bytes=size, offline=offline)


def _entries(db, include_originals):
    """All relative names come from checked database fields, never the checksum index."""
    for table,folder in [('assets','thumbs'),('faces','faces')]:
        for name, in db.execute(f"SELECT DISTINCT thumb FROM {table} WHERE thumb<>'' ORDER BY thumb"):
            if not isinstance(name,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}\.jpg',name):
                raise ValueError(BAD_BACKUP)
            yield f'{folder}/{name}',None,None
    if include_originals:
        for sid, root, rel, asset in db.execute('''SELECT s.id,s.root,l.relative_path,l.asset_id
                FROM sources s JOIN locations l ON s.id=l.source_id WHERE l.available=1
                ORDER BY s.id,l.relative_path'''):
            if not re.fullmatch('[a-f0-9]{32}',sid) or not re.fullmatch('[a-f0-9]{64}',asset):
                raise ValueError(BAD_BACKUP)
            parts=_parts(rel)
            if media_kind(Path(parts[-1])) is None:
                raise ValueError(BAD_BACKUP)
            yield f'originals/{sid}/{rel}',asset,Path(root).joinpath(*parts)


def _record(name,size,digest):
    return (json.dumps([name,size,digest],ensure_ascii=True,separators=(',',':'))+'\n').encode('ascii')


def _destination(parent: Path, vault=None, backup=None):
    parent=parent.expanduser().resolve(strict=True)
    if not parent.is_dir() or parent==parent.parent:
        raise ValueError('请选择独立的备份或恢复位置。')
    for folder in (parent,*parent.parents):
        if (folder/'vault.json').is_file() or is_backup(folder):
            raise ValueError('请选择资料库与备份以外的目录。')
    if backup and parent.is_relative_to(backup):
        raise ValueError('请选择资料库与备份以外的目录。')
    if vault:
        with vault.db() as db:
            for root, in db.execute('SELECT root FROM sources WHERE id NOT IN (SELECT source_id FROM detached_sources)'):
                if parent.is_relative_to(Path(root)):
                    raise ValueError('请将备份或恢复副本放到原始资料目录之外。')
    return parent


@contextmanager
def _stage(parent, label):
    destination=parent/f"Yorevia-{label}-{datetime.now():%Y%m%d-%H%M%S}-{uuid4().hex[:10]}"
    stage=Path(tempfile.mkdtemp(prefix='.yorevia-part-',dir=parent))
    try:
        yield stage, destination
        if os.path.lexists(destination):
            raise FileExistsError(destination)
        stage.rename(destination)
    finally:
        if stage.exists():
            shutil.rmtree(stage,ignore_errors=True)


def _write_snapshot(vault,stage,include_originals,progress,cancelled):
    _stop(cancelled)
    progress(0,0,'正在备份资料库')
    database=stage/'library.sqlite'
    with vault.db() as source, closing(sqlite3.connect(database)) as target:
        source.backup(target,pages=512,progress=lambda *_:_stop(cancelled))
        target.execute('PRAGMA journal_mode=DELETE')
    with _snapshot(database) as db, (stage/'checksums.jsonl').open('xb') as checks:
        counts=summary(db)
        total=2+counts['previews']+(counts['originals'] if include_originals else 0)
        index=hashlib.sha256()
        size=done=0
        def add(name,path,expected=None):
            nonlocal size,done
            dest=stage/name
            try:
                amount,digest=_copy_or_hash(path,None if dest==path else dest,cancelled)
            except InterruptedError:
                raise
            except (ValueError, OSError) as exc:
                if isinstance(exc,OSError) and not isinstance(exc,(PermissionError,FileNotFoundError)):
                    raise
                message=MISSING_ORIGINAL if expected else '资料库预览文件缺失或不可读取。请检查资料库。'
                raise ValueError(message) from exc
            if expected and expected!=digest:
                raise ValueError(MISSING_ORIGINAL)
            record=_record(name,amount,digest)
            checks.write(record)
            index.update(record)
            size+=amount
            done+=1
            progress(done,total,'正在复制备份文件')
        add('library.sqlite',database)
        add('identity.json',vault.root/'vault.json')
        for name,asset,source in _entries(db,include_originals):
            add(name,source if asset else vault.root/name,asset)
        if done!=total:
            raise ValueError(BAD_BACKUP)
    manifest={'format':FORMAT,'version':VERSION,'created_at':datetime.now(timezone.utc).isoformat(timespec='seconds'),
              'include_originals':include_originals,'counts':counts,'files':done,'bytes':size,'index_sha256':index.hexdigest()}
    (stage/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf8')


def _check_copy(folder,progress,cancelled,stage=None,expected_manifest=None):
    _stop(cancelled)
    manifest,signature=_small(folder/'manifest.json')
    if expected_manifest is not None and expected_manifest!=signature:
        raise ValueError('备份已变化，请重新校验。')
    if manifest.get('format')!=FORMAT or manifest.get('version')!=VERSION:
        raise ValueError('请选择受支持的 Yorevia 备份目录。')
    count=manifest.get('files')
    include=manifest.get('include_originals')
    if type(count) is not int or count<2 or type(include) is not bool:
        raise ValueError(BAD_BACKUP)
    _regular(folder/'checksums.jsonl')
    digest=hashlib.sha256()
    done=size=0
    label='正在恢复副本' if stage else '正在校验备份'
    progress(0,count,label)
    with (folder/'checksums.jsonl').open('rb') as checks:
        def visit(name,expected=None):
            nonlocal done,size
            path=folder/name
            target=None
            if stage:
                if name.startswith('originals/'):
                    target=stage/'Originals'/name[len('originals/'):]
                else:
                    target=stage/'YoreviaVault'/{
                        'identity.json':'vault.json', 'library.sqlite':'vault.sqlite'
                    }.get(name,name)
            amount,sha=_copy_or_hash(path,target,cancelled)
            line=_record(name,amount,sha)
            if checks.read(len(line))!=line or (expected and expected!=sha):
                raise ValueError(BAD_BACKUP)
            digest.update(line)
            done+=1
            size+=amount
            progress(done,count,label)
            return target or path

        database=visit('library.sqlite')
        identity,_=_small(visit('identity.json'))
        if identity.get('format')!='yorevia-vault' or identity.get('version')!=1 or not re.fullmatch(
                '[a-f0-9]{32}',identity.get('id','')):
            raise ValueError(BAD_BACKUP)
        with _snapshot(database) as db:
            _validate(db,cancelled)
            counts=summary(db)
            if counts!=manifest.get('counts') or count!=2+counts['previews']+(counts['originals'] if include else 0):
                raise ValueError(BAD_BACKUP)
            for name,asset,_ in _entries(db,include):
                # No access to paths from the original machine during verify or restore.
                visit(name,asset)
        if checks.read(1) or digest.hexdigest()!=manifest.get('index_sha256') or size!=manifest.get('bytes'):
            raise ValueError(BAD_BACKUP)
    _stop(cancelled)
    created=manifest.get('created_at')
    if not isinstance(created,str) or len(created)>64:
        raise ValueError(BAD_BACKUP)
    datetime.fromisoformat(created)
    return dict(created_at=created,manifest_id=signature,files=done,bytes=size,
                include_originals=include,counts=counts,path=str(folder))


def _rebind(stage, final, include, cancelled):
    # Only restored copies are immediately online. A reference-only source
    # requires a fresh native directory grant and a scan before use.
    vault=stage/'YoreviaVault'
    for directory in ('thumbs','faces','records','exports'):
        (vault/directory).mkdir(mode=0o700,exist_ok=True)
    with closing(sqlite3.connect(vault/'vault.sqlite')) as db:
        db.execute('PRAGMA trusted_schema=OFF')
        db.execute('PRAGMA foreign_keys=ON')
        with db:
            db.execute('DELETE FROM detached_sources')
            db.execute('DELETE FROM scan_reports')
            for sid, in db.execute('SELECT id FROM sources').fetchall():
                _stop(cancelled)
                if not re.fullmatch('[a-f0-9]{32}',sid):
                    raise ValueError(BAD_BACKUP)
                if include and (stage/'Originals'/sid).is_dir():
                    db.execute('UPDATE sources SET root=? WHERE id=?',(str(final/'Originals'/sid),sid))
                else:
                    db.execute('INSERT INTO detached_sources VALUES(?)',(sid,))
                    db.execute('UPDATE locations SET available=0,mtime_ns=-1 WHERE source_id=?',(sid,))
        _validate(db,cancelled)


def _run(operation):
    try:
        return operation()
    except InterruptedError:
        return {'cancelled':True}
    except (sqlite3.DatabaseError, json.JSONDecodeError, UnicodeError, TypeError, KeyError,
            FileNotFoundError, NotADirectoryError, IsADirectoryError) as exc:
        raise ValueError(BAD_BACKUP) from exc
    except OSError as exc:
        if exc.errno==errno.ENOSPC:
            raise ValueError('存储空间不足。已停止操作，原资料库保持不变。') from exc
        raise


def create(vault,destination,include_originals,progress,cancelled):
    if type(include_originals) is not bool:
        raise ValueError('请选择是否备份本地原件。')
    def perform():
        parent=_destination(Path(destination),vault)
        with _stage(parent,'Backup') as (stage,final):
            _write_snapshot(vault,stage,include_originals,progress,cancelled)
            # Verify the completed on-disk bytes before publishing the folder.
            info=_check_copy(stage,progress,cancelled)
            _stop(cancelled)
        return {**info,'path':str(final)}
    return _run(perform)


def verify(path,progress,cancelled):
    def perform():
        folder=Path(path).expanduser().resolve(strict=True)
        return _check_copy(folder,progress,cancelled)
    return _run(perform)


def restore(path,manifest_id,destination,vault,progress,cancelled):
    def perform():
        folder=Path(path).expanduser().resolve(strict=True)
        parent=_destination(Path(destination),vault,folder)
        with _stage(parent,'Restored') as (stage,final):
            info=_check_copy(folder,progress,cancelled,stage,manifest_id)
            _rebind(stage,final,info['include_originals'],cancelled)
            _stop(cancelled)
        return {**info,'path':str(final/'YoreviaVault')}
    return _run(perform)
