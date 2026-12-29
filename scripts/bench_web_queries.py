#!/usr/bin/env python3
"""Time SQLite queries on disposable synthetic rows. No photos, model inference or imports."""
from contextlib import closing
from pathlib import Path
from statistics import median
import sys
import tempfile
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'engine'))
from yorevia.vault import Vault


def seed(vault: Vault, size: int):
    def date(i):
        if i % 117 == 0:
            return None
        return f'{1998 + i % 24}-{i // 24 % 12 + 1:02}-{i // 288 % 28 + 1:02}'

    with vault.db() as db:
        db.executemany("INSERT INTO assets (id,kind,title,captured_at,created_at) VALUES(?,?,?,?,'2025')",
                       ((f'asset{i}', 'note' if i % 10 == 0 else 'photo', f'Test {i}', date(i)) for i in range(size)))
        db.executemany("INSERT INTO people (id,name,created_at) VALUES(?,?,'')",
                       ((f'p{i}', f'Name{i}') for i in range(100)))
        db.executemany("""INSERT INTO faces(id,asset_id,person_id,box,embedding,thumb,confidence)
                          VALUES(?,?,?,'',X'00','',1)""",
                       ((f'f{i}-{j}', f'asset{i}', f'p{(i+j)%100}') for i in range(size) if i % 10 for j in (0, 1)))
        db.executemany("""INSERT INTO stories (id,title,body,created_at,updated_at)
                          VALUES(?,'Title','Story text','','')""", ((f's{i}',) for i in range(0, size, 40)))
        db.executemany("INSERT INTO story_assets VALUES(?,?)",
                       ((f's{i}', f'asset{i}') for i in range(0, size, 40)))
        db.executemany("INSERT INTO story_people VALUES(?,?)",
                       ((f's{i}', f'p{i%100}') for i in range(0, size, 40)))


def run(vault: Vault, size: int):
    seed(vault, size)
    queries = [
        ('First page', vault.timeline, {'include_months': True, 'include_companions': True}),
        ('Date selection', vault.timeline, {'include_companions': True, 'limit': 1,
                                           'start_date':'2016-06-01','end_date':'2018-12-31'}),
        ('With stories', vault.timeline, {'include_months': True, 'stories': 'linked'}),
        ('Pair', vault.timeline, {'include_months': True, 'person_id': 'p1', 'with_person_id': 'p2'}),
        ('Text', vault.timeline, {'include_months': True, 'query': 'Test 11'}),
        ('Second page', vault.timeline, {'offset': 60}),
        ('People', vault.people, {}),
        ('Focused graph', vault.graph, {'focus_id': 'p1'}),
        ('Stories', vault.stories, {'with_cover': True}),
    ]
    print(f'{size:,} synthetic items, median of three calls')
    for label, method, params in queries:
        times = []
        for _ in range(3):
            start = perf_counter()
            result = method(**params)
            times.append(1000 * (perf_counter() - start))
        if label == 'Pair':
            assert result['total'] == size // 100
        if label == 'First page':
            assert result['companion_count']==100 and len(result['companions'])==8
        if label == 'Date selection':
            assert result['total']>0 and result['companion_count']>0
        if label == 'Focused graph':
            assert len(result['nodes']) == 100 and len(result['edges']) == 1
        print(f'{label:16} {median(times):8.2f} ms')


if __name__ == '__main__':
    for count in (10_000, 100_000):
        with tempfile.TemporaryDirectory(prefix='yorevia-synthetic-') as temporary:
            with closing(Vault(Path(temporary) / 'Vault')) as library:
                run(library, count)
