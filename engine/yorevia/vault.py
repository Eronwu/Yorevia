"""The user's on-disk vault: stable content IDs, SQLite, and portable exports."""
from __future__ import annotations
import base64
from contextlib import contextmanager
from datetime import datetime, timezone
import html
import json
import os
from pathlib import Path
import sqlite3
import uuid
import zipfile
from .media import checked_date, zoom_preview
from .importer import is_library, scan_source
from . import corrections


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def uid() -> str:
    return uuid.uuid4().hex


def atomic_text(path: Path, content: str) -> None:
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(content, encoding='utf-8')
    os.replace(temporary, path)


INCOMPLETE = '资料库标识或数据库缺失、损坏。请检查磁盘，或从完整备份恢复到新位置。'


def _existing_vault(root: Path) -> bool:
    """A selected damaged library must never become an empty one on open."""
    marker, database = root/'vault.json', root/'vault.sqlite'
    if not marker.exists() and not database.exists():
        if any((root/name).exists() for name in ('vault.sqlite-wal','vault.sqlite-shm','vault.json.tmp')):
            raise ValueError(INCOMPLETE)
        return False
    if (not marker.is_file() or not database.is_file() or marker.stat().st_size > 65536
            or database.stat().st_size < 100):
        raise ValueError(INCOMPLETE)
    try:
        metadata = json.loads(marker.read_bytes())
        if (not isinstance(metadata, dict) or metadata.get('format')!='yorevia-vault'
                or metadata.get('version')!=1 or uuid.UUID(hex=metadata['id']).hex!=metadata['id']):
            raise ValueError(INCOMPLETE)
    except (KeyError, ValueError, AttributeError, TypeError) as exc:
        raise ValueError(INCOMPLETE) from exc
    with database.open('rb') as stream:
        if stream.read(16)!=b'SQLite format 3\0':
            raise ValueError(INCOMPLETE)
    return True


class Vault:
    def __init__(self, root: Path):
        self.root = root.expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        if (self.root/'library.sqlite').exists() and (self.root/'manifest.json').exists():
            raise ValueError('请通过「恢复备份」打开备份副本。')
        for name in ('vault.sqlite', 'vault.sqlite-wal', 'vault.sqlite-shm', '.lock', 'vault.json',
                     'thumbs', 'faces', 'records', 'exports'):
            if (self.root / name).is_symlink() or (self.root / name).is_junction():
                raise ValueError('资料库内部不允许符号链接。请选择独立的本地目录。')
        existing = _existing_vault(self.root)
        for name in ('thumbs', 'faces', 'records', 'exports'):
            (self.root / name).mkdir(exist_ok=True, mode=0o700)
        self._lock = (self.root / '.lock').open('a+b')
        try:
            if os.name == 'nt':
                import msvcrt
                self._lock.seek(0)
                if not self._lock.read(1):
                    self._lock.write(b'0'); self._lock.flush()
                self._lock.seek(0)
                msvcrt.locking(self._lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self._lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (OSError, BlockingIOError) as exc:
            self._lock.close()
            raise ValueError('此资料库已被另一进程打开。请关闭后再试。') from exc
        try:
            with self.db(create=not existing) as db:
                version = db.execute('PRAGMA user_version').fetchone()[0]
                if version > 1:
                    raise ValueError('资料库来自更新版本，请升级 Yorevia 后打开。')
                if existing and not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='assets'").fetchone():
                    raise ValueError(INCOMPLETE)
                db.execute('PRAGMA journal_mode=WAL')
                db.executescript(Path(__file__).with_name('schema.sql').read_text(encoding='utf-8'))
                db.execute("UPDATE scan_reports SET status='interrupted' WHERE status='running'")
            if not (self.root / 'vault.json').exists():
                atomic_text(self.root / 'vault.json', json.dumps({'format': 'yorevia-vault', 'version': 1,
                            'id': uid(), 'created_at': now()}, ensure_ascii=False, indent=2))
        except Exception:
            self._lock.close()
            raise

    @contextmanager
    def db(self, *, create=False):
        # Only the initial creation may materialize a missing file. A lost
        # drive or moved library must not silently reopen as an empty database.
        path = self.root / 'vault.sqlite'
        mode = 'rwc' if create else 'rw'
        try:
            connection = sqlite3.connect(f'{path.as_uri()}?mode={mode}', uri=True, timeout=20)
        except sqlite3.OperationalError as exc:
            if not create and not path.is_file():
                raise ValueError(INCOMPLETE) from exc
            raise
        connection.row_factory = sqlite3.Row
        connection.execute('PRAGMA foreign_keys=ON')
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def close(self) -> None:
        try:
            if (self.root/'vault.sqlite').is_file():
                with self.db() as db:
                    db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
        finally:
            self._lock.close()

    def summary(self) -> dict:
        with self.db() as db:
            count = lambda table: db.execute(f'SELECT count(*) FROM {table}').fetchone()[0]
            periods = [dict(r) for r in db.execute('''SELECT substr(captured_at,1,4) AS year,
                       count(*) AS count,substr(min(captured_at),1,10) AS first,substr(max(captured_at),1,10) AS last
                       FROM assets WHERE captured_at IS NOT NULL GROUP BY year ORDER BY year DESC''')]
            years = [p['year'] for p in periods]
            return {'path': str(self.root), 'assets': count('assets'), 'people': count('people'),
                    'stories': count('stories'), 'years': years, 'periods': periods,
                    'has_local_photos': bool(db.execute('''SELECT 1 FROM assets a WHERE a.kind='photo'
                        AND EXISTS(SELECT 1 FROM locations l WHERE l.asset_id=a.id AND l.available=1)
                        LIMIT 1''').fetchone()),
                    'unknown_dates': db.execute('SELECT count(*) FROM assets WHERE captured_at IS NULL').fetchone()[0],
                    'sources': self._source_status(db)}

    @staticmethod
    def _source_status(db):
        # Do not send filenames and error details on each page navigation.
        result = []
        for row in db.execute('''SELECT s.*,r.status AS scan_status, r.updated_at AS scanned_at,
                   CASE WHEN r.status IN ('cancelled','interrupted') THEN r.report END AS checkpoint,
                   EXISTS(SELECT 1 FROM detached_sources d WHERE d.source_id=s.id) AS detached
                   FROM sources s LEFT JOIN scan_reports r ON s.id=r.source_id ORDER BY s.created_at'''):
            item = dict(row)
            checkpoint = item.pop('checkpoint')
            if checkpoint:
                report = json.loads(checkpoint)
                item.update(scan_processed=report['processed'],scan_force=report.get('force',False))
            result.append(item)
        return result

    def add_source(self, path: str) -> dict:
        root = Path(path).expanduser().resolve(strict=True)
        if not root.is_dir() or root == self.root or root.is_relative_to(self.root) or is_library(root):
            raise ValueError('请选原始资料目录，不能选资料库或其子目录。')
        with self.db() as db:
            existing = db.execute('SELECT * FROM sources WHERE root=?', (str(root),)).fetchone()
            if existing:
                db.execute('DELETE FROM detached_sources WHERE source_id=?', (existing['id'],))
                return dict(existing)
            item = {'id': uid(), 'root': str(root), 'name': root.name or str(root), 'created_at': now()}
            db.execute('INSERT INTO sources VALUES(:id,:root,:name,:created_at)', item)
            return item

    def relink_source(self, source_id: str, path: str) -> dict:
        root = Path(path).expanduser().resolve(strict=True)
        if not root.is_dir() or root.is_relative_to(self.root) or is_library(root):
            raise ValueError('请选原始资料目录，不能选资料库或其子目录。')
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            if not db.execute('SELECT 1 FROM detached_sources WHERE source_id=?', (source_id,)).fetchone():
                raise ValueError('此资料来源已连接或不存在。')
            if db.execute('SELECT 1 FROM sources WHERE id<>? AND root=?', (source_id, str(root))).fetchone():
                raise ValueError('这个文件夹已经连接到另一份来源。')
            db.execute('UPDATE sources SET root=?,name=? WHERE id=?', (str(root), root.name, source_id))
            db.execute('DELETE FROM detached_sources WHERE source_id=?', (source_id,))
            db.execute('UPDATE locations SET available=0,mtime_ns=-1 WHERE source_id=?', (source_id,))
        return {'id': source_id}

    def scan(self, source_id: str, progress, cancelled, force: bool = False) -> dict:
        try:
            return scan_source(self, source_id, progress, cancelled, force)
        except Exception:
            with self.db() as db:
                db.execute("UPDATE scan_reports SET status='interrupted' WHERE source_id=? AND status='running'", (source_id,))
            raise

    def scan_report(self, source_id: str) -> dict:
        with self.db() as db:
            row = db.execute('SELECT * FROM scan_reports WHERE source_id=?', (source_id,)).fetchone()
        if not row:
            raise ValueError('没有可用的导入记录。')
        return {**json.loads(row['report']), 'status': row['status'], 'updated_at': row['updated_at']}

    @staticmethod
    def _filter(filters: dict, alias: str = 'a') -> tuple[str, list]:
        terms, params = [], []
        year = filters.get('year')
        if year == 'unknown':
            terms.append(f'{alias}.captured_at IS NULL')
        elif year and year != 'all':
            if len(str(year)) != 4 or not str(year).isdigit():
                raise ValueError('无效年份')
            terms.append(f'{alias}.captured_at>=? AND {alias}.captured_at<?')
            params.extend((f'{year}-01-01', f'{year}-12-31Z'))
        # A timeline day is a calendar date, including the last day's EXIF times.
        start, end = filters.get('start_date'), filters.get('end_date')
        if start is not None or end is not None:
            if not all(isinstance(d, str) and checked_date(d) for d in (start, end)) or start > end:
                raise ValueError('请选择有效的起止日期。')
            terms.append(f'{alias}.captured_at>=? AND {alias}.captured_at<?')
            params.extend((start, end + 'Z'))
        for key in ('person_id', 'with_person_id'):
            person = filters.get(key)
            if person:
                terms.append(f'{alias}.id IN (SELECT asset_id FROM faces WHERE person_id=? AND ignored=0)')
                params.append(person)
        kind = filters.get('kind', 'all')
        if kind != 'all':
            if kind not in ('photo', 'video', 'note'):
                raise ValueError('无效资料类型')
            terms.append(f'{alias}.kind=?')
            params.append(kind)
        linked = filters.get('stories', 'all')
        if linked != 'all':
            if linked not in ('linked', 'unlinked'):
                raise ValueError('无效故事筛选')
            predicate = 'EXISTS' if linked == 'linked' else 'NOT EXISTS'
            terms.append(f'{predicate}(SELECT 1 FROM story_assets sa WHERE sa.asset_id={alias}.id)')
        # Retrieve a bounded batch of references without exposing paths or note bodies.
        ids = filters.get('asset_ids')
        if ids is not None:
            if not isinstance(ids, list) or len(ids) > 120 or not all(isinstance(i, str) for i in ids):
                raise ValueError('无效资料列表')
            terms.append(f"{alias}.id IN ({','.join('?' for _ in ids)})" if ids else '0')
            params.extend(ids)
        query = str(filters.get('query', '')).strip()[:200]
        if query:
            # Literal substring search, with bound parameters. No SQL or HTML execution.
            escaped = query.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
            terms.append(f"({alias}.title LIKE ? ESCAPE '\\' OR {alias}.note_text LIKE ? ESCAPE '\\' OR EXISTS(SELECT 1 FROM story_assets sa JOIN stories s ON s.id=sa.story_id WHERE sa.asset_id={alias}.id AND (s.body LIKE ? ESCAPE '\\' OR s.title LIKE ? ESCAPE '\\')))")
            params.extend([f'%{escaped}%']*4)
        return ' AND '.join(terms) or '1=1', params

    def index_baidu_photos(self, account, items, cancelled):
        with self.db() as db:
            for item in items:
                if cancelled():
                    db.rollback()
                    return {'cancelled': True, 'indexed': 0}
                existing = db.execute('SELECT asset_id FROM baidu_photos WHERE account=? AND fsid=?', (account,item['id'])).fetchone()
                if existing:
                    asset = existing['asset_id']
                    db.execute('UPDATE assets SET title=? WHERE id=?', (Path(item['name']).stem,asset))
                    db.execute('UPDATE baidu_photos SET path=?,size=?,mtime=? WHERE asset_id=?', (item['path'],item['size'],item['mtime'],asset))
                else:
                    asset = uid()
                    db.execute("INSERT INTO assets(id,kind,title,created_at) VALUES(?,'photo',?,?)", (asset,Path(item['name']).stem,now()))
                    db.execute('INSERT INTO baidu_photos(asset_id,account,fsid,path,size,mtime) VALUES(?,?,?,?,?,?)', (asset,account,item['id'],item['path'],item['size'],item['mtime']))
            if cancelled():
                db.rollback()
                return {'cancelled': True, 'indexed': 0}
        return {'cancelled': False, 'indexed': len(items)}

    def baidu_photo(self, asset_id):
        with self.db() as db:
            row = db.execute('SELECT * FROM baidu_photos WHERE asset_id=?', (asset_id,)).fetchone()
            return dict(row) if row else None

    def timeline(self, **filters) -> dict:
        where, params = self._filter(filters)
        limit, offset = min(max(int(filters.get('limit', 60)), 1), 120), max(int(filters.get('offset', 0)), 0)
        direction = 'ASC' if filters.get('order') == 'oldest' else 'DESC'
        month = filters.get('month')
        include_months = filters.get('include_months') is True
        months = []
        with self.db() as db:
            # Keep the month chooser, result count and page in the same snapshot during a scan.
            db.execute('BEGIN')
            if include_months:
                months = [dict(row) for row in db.execute(f'''
                    SELECT coalesce(substr(a.captured_at,1,7),'unknown') AS month, count(*) AS count
                    FROM assets a WHERE {where} GROUP BY month ORDER BY month='unknown', month {direction}
                ''', params)]
            if month and month != 'all':
                if month == 'unknown':
                    where += ' AND a.captured_at IS NULL'
                else:
                    checked_date(f'{month}-01')
                    where += ' AND a.captured_at>=? AND a.captured_at<?'
                    params.extend((f'{month}-01',f'{month}-31Z'))
            if include_months:
                total = sum(m['count'] for m in months if not month or month in ('all', m['month']))
            else:
                total = db.execute(f'SELECT count(*) FROM assets a WHERE {where}', params).fetchone()[0]
            rows = db.execute(f'''SELECT a.id,a.kind,a.title,a.captured_at,a.date_source,a.width,a.height,a.thumb,
                CASE WHEN a.kind='note' AND ? THEN substr(a.note_text,1,160) END AS excerpt,
                (EXISTS(SELECT 1 FROM locations l WHERE l.asset_id=a.id AND l.available=1) OR EXISTS(SELECT 1 FROM baidu_photos b WHERE b.asset_id=a.id)) AS available,
                EXISTS(SELECT 1 FROM baidu_photos b WHERE b.asset_id=a.id) AS remote_photo,
                (SELECT count(DISTINCT person_id) FROM faces f WHERE f.asset_id=a.id AND f.ignored=0) AS people_count,
                (SELECT count(*) FROM story_assets s WHERE s.asset_id=a.id) AS story_count
                FROM assets a WHERE {where} ORDER BY a.captured_at IS NULL,a.captured_at {direction},a.id LIMIT ? OFFSET ?''',
                [filters.get('include_excerpt') is True, *params, limit, offset]).fetchall()
            companions = None
            if filters.get('include_companions') is True:
                # The strip is derived from the whole filtered result and the
                # same snapshot as the displayed page. No hidden or off-period
                # sightings are used, including for the representative crop.
                companions = []
                companion_count = 0
                if total and db.execute('SELECT 1 FROM faces WHERE ignored=0 LIMIT 1').fetchone():
                    # An unfiltered list can use the person/asset covering index.
                    # In a range, traverse matching assets first, leaving embeddings untouched.
                    source = ('faces f' if where=='1=1' else
                              'assets a CROSS JOIN faces f INDEXED BY ix_faces_active_asset ON f.asset_id=a.id')
                    take=min(100,max(1,int(filters.get('companion_limit',8))))
                    skip=max(0,int(filters.get('companion_offset',0)))
                    name=str(filters.get('companion_query','')).strip()[:100]
                    for r in db.execute(f'''WITH hits AS (
                        SELECT f.person_id,count(DISTINCT f.asset_id) AS n,min(f.rowid) AS crop
                        FROM {source} WHERE f.ignored=0 AND {where} GROUP BY f.person_id)
                        SELECT p.id,p.name,h.n AS count,picture.id AS face_id,count(*) OVER() AS total
                        FROM hits h JOIN people p ON p.id=h.person_id JOIN faces picture ON picture.rowid=h.crop
                        WHERE instr(lower(coalesce(nullif(p.name,''),substr(p.id,1,4))),lower(?))>0
                        ORDER BY h.n DESC,p.created_at,p.id LIMIT ? OFFSET ?''', [*params,name,take,skip]):
                        row = dict(r)
                        companion_count = row.pop('total')
                        companions.append(row)
                selected = [dict(r) for r in db.execute('SELECT id,name FROM people WHERE id IN (?,?)',
                           (filters.get('person_id'), filters.get('with_person_id')))]
        page = {'items': [dict(r) for r in rows], 'total': total, 'offset': offset, 'limit': limit}
        if include_months:
            page['months'] = months
        if companions is not None:
            page.update(companions=companions, companion_count=companion_count, selected_people=selected)
        return page

    def asset_path(self, asset_id: str) -> Path:
        with self.db() as db:
            locations = db.execute('SELECT s.root,l.relative_path FROM locations l JOIN sources s ON s.id=l.source_id WHERE l.asset_id=? AND l.available=1', (asset_id,)).fetchall()
        for location in locations:
            root = Path(location['root']).resolve()
            path = root / location['relative_path']
            resolved = path.resolve()
            if resolved.is_relative_to(root) and not path.is_symlink() and resolved.is_file():
                return resolved
        raise ValueError('原文件暂时离线或已移动；请连接磁盘后重新扫描。故事与人物索引仍然保留。')

    def image(self, asset_id: str | None = None, face_id: str | None = None, variant: str = 'grid') -> dict:
        if asset_id and not face_id and variant == 'zoom':
            with self.db() as db:
                local = db.execute("""SELECT 1 FROM assets WHERE id=? AND kind='photo'
                                   AND (width>1280 OR height>960)""", (asset_id,)).fetchone()
            if local:
                try:
                    preview = zoom_preview(self.asset_path(asset_id), asset_id)
                    if preview:
                        return {'data': 'data:image/jpeg;base64,' + base64.b64encode(preview).decode('ascii')}
                except (ValueError, OSError):
                    pass  # An unavailable original must not replace the displayed thumbnail.
            return {'data': None}
        with self.db() as db:
            if face_id:
                row = db.execute('SELECT thumb FROM faces WHERE id=? AND (ignored=0 OR ?)', (face_id,variant=='review')).fetchone(); directory = 'faces'
            else:
                row = db.execute('SELECT thumb FROM assets WHERE id=?', (asset_id,)).fetchone(); directory = 'thumbs'
        if not row or not row['thumb']:
            return {'data': None}
        path = (self.root / directory / row['thumb']).resolve()
        if not path.is_relative_to(self.root / directory) or not path.is_file():
            return {'data': None}
        if path.stat().st_size > 4 * 1024 * 1024:
            raise ValueError('缩略图超出安全大小')
        return {'data': 'data:image/jpeg;base64,' + base64.b64encode(path.read_bytes()).decode('ascii')}

    def detail(self, asset_id: str) -> dict:
        with self.db() as db:
            row = db.execute('SELECT * FROM assets WHERE id=?', (asset_id,)).fetchone()
            if not row:
                raise ValueError('资料不存在')
            item = dict(row)
            remote = db.execute('SELECT path FROM baidu_photos WHERE asset_id=?', (asset_id,)).fetchone()
            item['remote_photo'] = bool(remote)
            item['faces'] = [dict(r) for r in db.execute('''SELECT f.id,f.person_id,f.confidence,p.name,f.locked FROM faces f
                 JOIN people p ON p.id=f.person_id WHERE f.asset_id=? AND f.ignored=0''', (asset_id,))]
            item['stories'] = [dict(r) for r in db.execute('SELECT s.* FROM stories s JOIN story_assets sa ON sa.story_id=s.id WHERE sa.asset_id=? ORDER BY s.created_at', (asset_id,))]
            item['locations'] = [dict(r) for r in db.execute('SELECT s.name,l.relative_path,l.available FROM locations l JOIN sources s ON s.id=l.source_id WHERE l.asset_id=?', (asset_id,))]
            if remote:
                item['locations'].append({'name':'Baidu Netdisk','relative_path':remote['path'].lstrip('/'),'available':1})
            return item

    def set_date(self, asset_id: str, date: str | None) -> dict:
        date = checked_date(date)
        with self.db() as db:
            if not db.execute('SELECT 1 FROM assets WHERE id=?', (asset_id,)).fetchone():
                raise ValueError('资料不存在')
            db.execute("UPDATE assets SET captured_at=?,date_source='manual',date_manual=1 WHERE id=?", (date,asset_id))
        return {'ok': True}

    def people(self, **filters) -> list:
        where, params = self._filter(filters)
        period = bool(filters.get('start_date')) or filters.get('year') not in (None, '', 'all')
        with self.db() as db:
            return self._people(db, where, params, only_seen=period)

    @staticmethod
    def _people(db, where, params, *, only_seen: bool) -> list:
        if not db.execute('SELECT 1 FROM people LIMIT 1').fetchone():
            return []
        # Traverse the compact asset index once, rather than fetching each
        # asset (and its note body) once per face. Preserve people without
        # sightings outside a year-specific view, including after erasure.
        # For all time, seek the face index in asset-ID order. Date order
        # causes one random lookup per asset across the entire collection.
        index = 'INDEXED BY ix_assets_id_date' if where=='1=1' else ''
        rows = db.execute(f'''SELECT p.id,p.name,p.description,
           coalesce(s.count,0) AS count,s.first_seen,s.last_seen,
           (SELECT f2.id FROM faces f2 WHERE f2.person_id=p.id AND f2.ignored=0 ORDER BY f2.confidence DESC LIMIT 1) AS face_id
           FROM people p LEFT JOIN (
               SELECT f.person_id,count(DISTINCT a.id) AS count,
                      min(a.captured_at) AS first_seen,max(a.captured_at) AS last_seen
               FROM assets a {index} CROSS JOIN faces f INDEXED BY ix_faces_active_asset ON a.id=f.asset_id
               WHERE f.ignored=0 AND {where} GROUP BY f.person_id
           ) s ON s.person_id=p.id
           {'WHERE s.count>0' if only_seen else ''} ORDER BY count DESC,p.created_at,p.id''', params).fetchall()
        return [dict(r) for r in rows]

    def rename_person(self, person_id: str, name: str, description: str = '') -> dict:
        if len(name) > 100 or len(description) > 5000:
            raise ValueError('名字或说明过长')
        with self.db() as db:
            if not db.execute('SELECT 1 FROM people WHERE id=?',(person_id,)).fetchone():
                raise ValueError('人物不存在')
            db.execute('UPDATE people SET name=?,description=? WHERE id=?', (name.strip(),description,person_id))
        return {'ok': True}

    def preview_merge(self, keep: str, merge: str) -> dict:
        with self.db() as db:
            db.execute('BEGIN')
            return corrections.preview(db,keep,merge)[1]

    def merge_people(self, keep: str, merge: str, version=None) -> dict:
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            before,impact=corrections.preview(db,keep,merge)
            if version is not None and version!=impact['version']:
                raise ValueError(corrections.STALE)
            retained = db.execute('SELECT name,description FROM people WHERE id=?',(keep,)).fetchone()
            donor = db.execute('SELECT name,description FROM people WHERE id=?',(merge,)).fetchone()
            name = retained['name'] or donor['name']
            notes = [retained['description']] if retained['description'] else []
            if donor['name'] and donor['name'] != name:
                notes.append('曾用称呼：' + donor['name'])
            if donor['description'] and donor['description'] != retained['description']:
                notes.append(donor['description'])
            db.execute('UPDATE people SET name=?,description=? WHERE id=?',(name,'\n\n'.join(notes),keep))
            db.execute('UPDATE faces SET person_id=?,locked=1 WHERE person_id=?',(keep,merge))
            for row in db.execute('SELECT * FROM relationships WHERE a=? OR b=?',(merge,merge)).fetchall():
                a, b = (keep if row['a']==merge else row['a']), (keep if row['b']==merge else row['b'])
                if a==b:
                    db.execute('DELETE FROM relationships WHERE id=?',(row['id'],))
                else:
                    db.execute('UPDATE relationships SET a=?,b=? WHERE id=?',(a,b,row['id']))
            corrections.bump_references(db,merge)
            db.execute('INSERT OR IGNORE INTO story_people SELECT story_id,? FROM story_people WHERE person_id=?',(keep,merge))
            db.execute('DELETE FROM story_people WHERE person_id=?',(merge,))
            db.execute('INSERT OR IGNORE INTO draft_people SELECT draft_id,? FROM draft_people WHERE person_id=?', (keep,merge))
            db.execute('DELETE FROM draft_people WHERE person_id=?', (merge,))
            db.execute('DELETE FROM people WHERE id=?',(merge,))
            record=corrections.remember(db,'merge',{'group':[keep,merge]},before,
                                        (keep,name),donor['name'],impact['faces'])
        return {'ok': True,'correction_id': record}

    def split_face(self, face_id: str, name: str = '') -> dict:
        with self.db() as db:
            row = db.execute('SELECT person_id FROM faces WHERE id=?',(face_id,)).fetchone()
            if not row:
                raise ValueError('人脸不存在')
            return corrections.correct(db,'split',row[0],[face_id],name=name)

    def correct_faces(self, **params):
        with self.db() as db:
            return corrections.correct(db,**params)

    def correction_history(self):
        with self.db() as db:
            return corrections.history(db)

    def undo_correction(self, correction_id):
        with self.db() as db:
            return corrections.undo(db,correction_id)

    def person_faces(self, person_id: str, offset: int = 0, view: str='all', limit: int=100) -> dict:
        if view not in ('all','pending','confirmed','ignored'):
            raise ValueError('无效的人像筛选')
        offset,limit=max(0,int(offset)),min(100,max(1,int(limit)))
        with self.db() as db:
            db.execute('BEGIN')
            if not db.execute('SELECT 1 FROM people WHERE id=?',(person_id,)).fetchone():
                raise ValueError('人物不存在')
            counts=dict(db.execute("""SELECT count(*) FILTER(WHERE ignored=0) AS total,
                count(*) FILTER(WHERE ignored=0 AND locked=0) AS pending,
                count(*) FILTER(WHERE ignored=0 AND locked=1) AS confirmed,
                count(*) FILTER(WHERE ignored=1) AS ignored FROM faces WHERE person_id=?""",(person_id,)).fetchone())
            total=counts['total' if view=='all' else view]
            offset=min(offset, max(0, (total-1)//limit)*limit)
            status={'all':'f.ignored=0','pending':'f.ignored=0 AND f.locked=0',
                    'confirmed':'f.ignored=0 AND f.locked=1','ignored':'f.ignored=1'}[view]
            rows=db.execute(f"""SELECT f.id,f.asset_id,f.locked,f.ignored,a.captured_at,a.title FROM faces f
               JOIN assets a ON a.id=f.asset_id WHERE f.person_id=? AND {status}
               ORDER BY a.captured_at DESC,f.id LIMIT ? OFFSET ?""",(person_id,limit,offset)).fetchall()
        return {'items':[dict(r) for r in rows], 'total':total, 'counts':counts, 'offset':offset,'limit':limit}

    def graph(self, **filters) -> dict:
        where, params = self._filter(filters)
        focus = filters.get('focus_id')
        year = filters.get('year')
        with self.db() as db:
            # Read the people, labels and evidence together, including during a scan.
            db.execute('BEGIN')
            nodes = self._people(db, where, params, only_seen=year == 'unknown')
            relation = [dict(r) for r in db.execute('SELECT * FROM relationships')]
            first, last = filters.get('start_date'), filters.get('end_date')
            if year not in (None, '', 'all', 'unknown'):
                first = max(first or '', f'{year}-01-01')
                last = min(last or '9999-12-31', f'{year}-12-31')
            if first:
                relation = [r for r in relation if first <= last
                            and (not r['start_date'] or r['start_date'] <= last)
                            and (not r['end_date'] or r['end_date'] >= first)]
                # A dated relationship is independent of photos that year. A
                # wholly undated label by itself cannot place someone in a year.
                recorded = {person for r in relation if r['start_date'] or r['end_date']
                            for person in (r['a'], r['b'])}
                nodes = [p for p in nodes if p['count'] or p['id'] in recorded]
            if first or year not in (None, '', 'all'):
                visible = {p['id'] for p in nodes}
                relation = [r for r in relation if r['a'] in visible and r['b'] in visible]
            if filters.get('auto_focus') and not any(p['id'] == focus for p in nodes):
                focus = nodes[0]['id'] if nodes else None
            if not nodes and filters.get('auto_focus'):
                return {'nodes': [], 'edges': [], 'relationships': []}
            pairs = 'f1.person_id < f2.person_id'
            if focus:
                # A person's complete list must not depend on the 300 strongest global pairs.
                pairs = 'f1.person_id <> f2.person_id'
                where += ' AND f1.person_id=?'
                params.append(focus)
                relation = [r for r in relation if focus in (r['a'], r['b'])]
            edges = [dict(r) for r in db.execute(f'''SELECT min(f1.person_id,f2.person_id) AS a,
                max(f1.person_id,f2.person_id) AS b,count(DISTINCT a.id) AS count,
                min(a.captured_at) AS first_seen, max(a.captured_at) AS last_seen
                FROM faces f1 JOIN faces f2 ON f1.asset_id=f2.asset_id AND {pairs}
                JOIN assets a ON a.id=f1.asset_id WHERE f1.ignored=0 AND f2.ignored=0 AND {where}
                GROUP BY f1.person_id,f2.person_id ORDER BY count DESC,f1.person_id,f2.person_id
                {'' if focus else 'LIMIT 300'}''',params)]
        return {'nodes': nodes, 'edges': edges, 'relationships': relation}

    def add_relationship(self, a: str, b: str, label: str, start_date=None, end_date=None) -> dict:
        start_date,end_date=checked_date(start_date),checked_date(end_date)
        if a==b or not label.strip() or len(label)>100 or (start_date and end_date and start_date>end_date):
            raise ValueError('请检查关系双方、名称与起止日期')
        item=dict(id=uid(),a=a,b=b,label=label.strip(),start_date=start_date,end_date=end_date)
        with self.db() as db:
            db.execute('INSERT INTO relationships VALUES(:id,:a,:b,:label,:start_date,:end_date)',item)
        return item

    def revise_relationship(self, previous: dict, label: str, start_date=None, end_date=None) -> dict:
        start_date, end_date = checked_date(start_date), checked_date(end_date)
        if not label.strip() or len(label) > 100 or (start_date and end_date and start_date > end_date):
            raise ValueError('请检查关系双方、名称与起止日期')
        with self.db() as db:
            self._check_relationship(db, previous)
            db.execute('UPDATE relationships SET label=?,start_date=?,end_date=? WHERE id=?',
                       (label.strip(), start_date, end_date, previous['id']))
        return {'ok': True}

    @staticmethod
    def _check_relationship(db, previous):
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT * FROM relationships WHERE id=?', (previous['id'],)).fetchone()
        if not row or dict(row) != previous:
            raise ValueError('这条关系已变更。请刷新图谱后再试。')

    def remove_relationship(self, previous: dict) -> dict:
        with self.db() as db:
            self._check_relationship(db, previous)
            db.execute('DELETE FROM relationships WHERE id=?', (previous['id'],))
        return {'ok': True}

    def list_drafts(self) -> list:
        with self.db() as db:
            return [dict(row) for row in db.execute(
                'SELECT draft_id,story_id,title,updated_at FROM story_drafts ORDER BY updated_at DESC'
            )]

    def get_draft(self, draft_id: str) -> dict:
        with self.db() as db:
            db.execute('BEGIN')
            row = db.execute('SELECT * FROM story_drafts WHERE draft_id=?', (draft_id,)).fetchone()
            if not row:
                raise ValueError('草稿已变更或移除。请重新打开草稿。')
            draft = dict(row)
            draft['asset_ids'] = [r[0] for r in db.execute('SELECT asset_id FROM draft_assets WHERE draft_id=?', (draft_id,))]
            draft['person_ids'] = [r[0] for r in db.execute('SELECT person_id FROM draft_people WHERE draft_id=?', (draft_id,))]
            return draft

    @staticmethod
    def _require_draft(db, draft_id, revision):
        row = db.execute('SELECT * FROM story_drafts WHERE draft_id=?', (draft_id,)).fetchone()
        if not row or type(revision) is not int or row['revision'] != revision:
            raise ValueError('草稿已变更或移除。请重新打开草稿。')
        return row

    def save_draft(self, title: str, body: str, happened_at=None, asset_ids=None, person_ids=None,
                   story_id=None, base_updated_at=None, draft_id=None, revision=None) -> dict:
        # Drafts accept a blank title and preserve whitespace, unlike final stories.
        if not isinstance(title, str) or not isinstance(body, str) or len(title)>200 or len(body)>200_000:
            raise ValueError('标题最多 200 字，正文最多 20 万字。')
        for ids in (asset_ids, person_ids):
            if ids is not None and (not isinstance(ids, list) or not all(isinstance(i, str) for i in ids)):
                raise ValueError('草稿引用无效。')
        if (story_id is None) != (base_updated_at is None):
            raise ValueError('草稿引用无效。')
        happened_at = checked_date(happened_at)
        stamp = datetime.now(timezone.utc).isoformat(timespec='microseconds')
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            if draft_id is None:
                if revision is not None:
                    raise ValueError('草稿引用无效。')
                draft_id, revision = uid(), 1
                db.execute('INSERT INTO story_drafts VALUES(?,?,?,?,?,?,?,?)',
                           (draft_id, revision, story_id, base_updated_at, title, body, happened_at, stamp))
            else:
                row = self._require_draft(db, draft_id, revision)
                if row['story_id'] != story_id or row['base_updated_at'] != base_updated_at:
                    raise ValueError('草稿引用无效。')
                revision += 1
                db.execute('''UPDATE story_drafts SET title=?,body=?,happened_at=?,updated_at=?,revision=?
                              WHERE draft_id=?''', (title, body, happened_at, stamp, revision, draft_id))
                db.execute('DELETE FROM draft_assets WHERE draft_id=?', (draft_id,))
                db.execute('DELETE FROM draft_people WHERE draft_id=?', (draft_id,))
            db.executemany('INSERT INTO draft_assets VALUES(?,?)', [(draft_id, a) for a in set(asset_ids or [])])
            db.executemany('INSERT INTO draft_people VALUES(?,?)', [(draft_id, p) for p in set(person_ids or [])])
        return {'draft_id': draft_id, 'revision': revision}

    def discard_draft(self, draft_id: str, revision: int) -> dict:
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            self._require_draft(db, draft_id, revision)
            db.execute('DELETE FROM story_drafts WHERE draft_id=?', (draft_id,))
        return {'ok': True}

    def save_story(self, title: str, body: str, happened_at=None, asset_ids=None, person_ids=None, story_id=None,
                   draft_id=None, revision=None, base_updated_at=None, as_copy=False) -> dict:
        if not title.strip() or len(title)>200 or len(body)>200_000:
            raise ValueError('请填写标题；标题最多 200 字，正文最多 20 万字。')
        happened_at=checked_date(happened_at)
        stamp=datetime.now(timezone.utc).isoformat(timespec='microseconds')
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            if draft_id is not None:
                row = self._require_draft(db, draft_id, revision)
                if row['story_id'] != story_id or row['base_updated_at'] != base_updated_at:
                    raise ValueError('草稿引用无效。')
                # Cleared only if the story *and* all its references commit.
                db.execute('DELETE FROM story_drafts WHERE draft_id=?', (draft_id,))
            if as_copy is True:
                story_id = None
            story_id = story_id or uid()
            previous=db.execute('SELECT created_at,updated_at FROM stories WHERE id=?',(story_id,)).fetchone()
            if as_copy is not True and base_updated_at is not None and (not previous or previous['updated_at'] != base_updated_at):
                raise ValueError('故事已在其他窗口更新。请另存为新故事，保留两个版本。')
            db.execute('''INSERT INTO stories VALUES(?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
                title=excluded.title,body=excluded.body,happened_at=excluded.happened_at,updated_at=excluded.updated_at''',
                (story_id,title.strip(),body,happened_at,previous['created_at'] if previous else stamp,stamp))
            db.execute('DELETE FROM story_assets WHERE story_id=?',(story_id,))
            db.execute('DELETE FROM story_people WHERE story_id=?',(story_id,))
            for asset_id in set(asset_ids or []):
                db.execute('INSERT INTO story_assets VALUES(?,?)',(story_id,asset_id))
            for person_id in set(person_ids or []):
                db.execute('INSERT INTO story_people VALUES(?,?)',(story_id,person_id))
        return {'id':story_id}

    def stories(self, *, story_id: str | None = None, with_cover: bool = False) -> list:
        """Batch references in one snapshot, without loading every story for a photo edit."""
        subset = ' WHERE id=?' if story_id is not None else ''
        refs = ' WHERE story_id=?' if story_id is not None else ''
        params = (story_id,) if story_id is not None else ()
        with self.db() as db:
            db.execute('BEGIN')
            result = {row['id']: dict(row, asset_ids=[], person_ids=[]) for row in db.execute(
                'SELECT * FROM stories' + subset + ' ORDER BY happened_at IS NULL,happened_at DESC,created_at DESC,id', params)}
            if not result:
                return []
            for row in db.execute("""SELECT story_id,asset_id,thumb FROM story_assets
                                     JOIN assets ON id=asset_id""" + refs +
                                  ' ORDER BY story_id,captured_at IS NULL,captured_at DESC,asset_id', params):
                story = result[row['story_id']]
                story['asset_ids'].append(row['asset_id'])
                # Only cached local media can be a cover. Never fetch a remote preview for the index.
                if with_cover and row['thumb']:
                    story.setdefault('cover_id', row['asset_id'])
            for row in db.execute('SELECT story_id,person_id FROM story_people' + refs +
                                  ' ORDER BY story_id,person_id', params):
                result[row['story_id']]['person_ids'].append(row['person_id'])
            return list(result.values())

    def analyze_faces(self, progress, cancelled, engine=None) -> dict:
        import numpy as np
        from PIL import Image
        from .faces import FaceEngine, candidate, normalize
        engine=engine or FaceEngine()
        with self.db() as db:
            assets=db.execute("SELECT id FROM assets a WHERE kind='photo' AND face_status<>'done' AND EXISTS(SELECT 1 FROM locations l WHERE l.asset_id=a.id AND l.available=1) ORDER BY captured_at,id").fetchall()
            prototypes={}
            for person in db.execute('SELECT id FROM people'):
                vectors=[np.frombuffer(r[0],dtype='<f4') for r in db.execute('SELECT embedding FROM faces WHERE person_id=? AND ignored=0',(person['id'],))]
                if vectors:
                    prototypes[person['id']]=normalize(np.mean(vectors,axis=0))
        errors=[]; added=0
        for index, asset in enumerate(assets):
            if cancelled():
                return {'cancelled':True,'faces':added,'errors':errors}
            created_thumbs = []
            try:
                detections=engine.detect(self.asset_path(asset['id']))
                used=set()
                next_prototypes = dict(prototypes)
                created_thumbs = []
                committed_faces = 0
                with self.db() as db:
                    for detection in detections:
                        vector=detection['embedding']; person_id=candidate(vector,next_prototypes,used)
                        if person_id is None:
                            person_id=uid()
                            db.execute('INSERT INTO people VALUES(?,?,?,?)',(person_id,'','',now()))
                        used.add(person_id)
                        face_id=uid(); thumb=f'{face_id}.jpg'
                        from .media import write_jpeg
                        created_thumbs.append(self.root/'faces'/thumb)
                        write_jpeg(Image.fromarray(detection['crop']),created_thumbs[-1],(160,160))
                        db.execute('INSERT INTO faces VALUES(?,?,?,?,?,?,?,0,0)',(face_id,asset['id'],person_id,detection['box'],
                                   np.asarray(vector,dtype='<f4').tobytes(),thumb,detection['confidence']))
                        vectors=[np.frombuffer(r[0],dtype='<f4') for r in db.execute('SELECT embedding FROM faces WHERE person_id=? AND ignored=0',(person_id,))]
                        next_prototypes[person_id]=normalize(np.mean(vectors,axis=0)); committed_faces+=1
                    db.execute("UPDATE assets SET face_status='done' WHERE id=?",(asset['id'],))
                prototypes = next_prototypes
                added += committed_faces
            except Exception as exc:
                for thumbnail in created_thumbs:
                    thumbnail.unlink(missing_ok=True)
                if len(errors)<100:
                    errors.append({'asset_id':asset['id'],'message':str(exc)[:300]})
                with self.db() as db:
                    db.execute("UPDATE assets SET face_status='error' WHERE id=?",(asset['id'],))
            progress(index+1,len(assets),'本地人像归类')
        return {'faces':added,'processed':len(assets),'errors':errors,'cancelled':False}

    def erase_biometrics(self) -> dict:
        # User-written names/stories/relationships survive; all biometric rows/crops are removed.
        with self.db() as db:
            db.execute('DELETE FROM correction_history')
            db.execute('DELETE FROM faces')
            db.execute("UPDATE assets SET face_status='pending' WHERE kind='photo'")
        for file in (self.root/'faces').glob('*.jpg'):
            file.unlink(missing_ok=True)
        return {'ok':True,'note':'已移除逻辑记录与缓存，不保证 SSD、文件系统快照或旧备份中的物理抹除。'}

    def export(self, locale: object = None) -> dict:
        """Portable snapshot; locale changes only the HTML presentation."""
        lang = 'en' if locale == 'en' else 'zh-CN'
        labels = {
            'en': {
                'title': 'Yorevia · Life Atlas',
                'tagline': 'Your memories belong to you.',
                'description': 'Personal archive export · excludes original media and face embeddings',
                'unknown_date': 'Date unconfirmed',
                'empty': 'No stories yet. The archive index is in manifest.json.',
            },
            'zh-CN': {
                'title': 'Yorevia · 往途',
                'tagline': '往途 · 记忆属于你。',
                'description': '个人档案导出 · 不含原始媒体和人脸特征向量',
                'unknown_date': '时间待确认',
                'empty': '尚未写下故事。资料索引保存在 manifest.json 中。',
            },
        }[lang]
        with self.db() as db:
            assets=[dict(r) for r in db.execute('SELECT id,kind,title,captured_at,date_source,thumb FROM assets ORDER BY captured_at')]
            people=[dict(r) for r in db.execute('SELECT * FROM people')]
            relations=[dict(r) for r in db.execute('SELECT * FROM relationships')]
            # Root paths and GPS omitted from export; relative location references are explicit.
            locations=[dict(r) for r in db.execute('SELECT s.name AS source,l.relative_path,l.asset_id FROM locations l JOIN sources s ON s.id=l.source_id')]
        stories=self.stories()
        manifest={'format':'yorevia-export','version':1,'created_at':now(),'assets':assets,'people':people,
                  'relationships':relations,'stories':stories,'locations':locations,
                  'omitted':['original_files','face_embeddings','absolute_source_paths','gps']}
        name='Yorevia-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+uid()[:6]+'.zip'
        output=self.root/'exports'/name
        by_id={a['id']:a for a in assets}
        chapters=[]
        with zipfile.ZipFile(output,'w',compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr('manifest.json',json.dumps(manifest,ensure_ascii=False,indent=2))
            for story in reversed(stories):
                metadata={'id':story['id'],'date':story['happened_at'],'assets':story['asset_ids'],'people':story['person_ids']}
                archive.writestr(f"stories/{story['id']}.md",f"<!-- {json.dumps(metadata,ensure_ascii=False)} -->\n# {story['title']}\n\n{story['body']}\n")
                images=[]
                for asset_id in story['asset_ids']:
                    a=by_id.get(asset_id)
                    if a and a['thumb']:
                        images.append(f'<img src="thumbs/{html.escape(a["thumb"])}" alt="{html.escape(a["title"],quote=True)}">')
                chapters.append(f'<article><small>{html.escape(story["happened_at"] or labels["unknown_date"])}</small><h2>{html.escape(story["title"])}</h2><p>{html.escape(story["body"])}</p>{"".join(images)}</article>')
            for a in assets:
                if a['thumb']:
                    path=(self.root/'thumbs'/a['thumb']).resolve()
                    if path.is_relative_to(self.root/'thumbs') and path.is_file():
                        archive.write(path,'thumbs/'+a['thumb'])
            markup=(
                f'<!doctype html><html lang="{lang}"><meta charset="utf-8">'
                '<meta name="viewport" content="width=device-width,initial-scale=1">'
                f'<title>{labels["title"]}</title>'
                '<style>body{background:#f5f2ea;color:#2f3631;max-width:800px;padding:50px 24px;margin:auto;font:18px/1.8 Georgia,serif}h1{font-size:64px;font-weight:400}h2{font-weight:400}p{white-space:pre-wrap}article{border-top:1px solid #d9d3c7;margin-top:50px;padding-top:20px;break-inside:avoid}img{max-width:100%;max-height:550px}small{color:#717a70}@media print{body{background:white}article{break-before:page}}</style>'
                f'<header><h1>Yorevia</h1><p>{labels["tagline"]}</p>'
                f'<small>{labels["description"]}</small></header>'
                + ''.join(chapters or [f'<p>{labels["empty"]}</p>']) + '</html>'
            )
            archive.writestr('index.html',markup)
        return {'path':str(output),'filename':name,'size':output.stat().st_size}
