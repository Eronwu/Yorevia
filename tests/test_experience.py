"""Synthetic boundaries for the timeline, photo viewer, relationship graph and story picker."""
import base64
from io import BytesIO

import pytest
from PIL import Image

from yorevia.media import hash_file
from yorevia.service import Service
from yorevia.vault import Vault


@pytest.fixture
def library(tmp_path):
    vault = Vault(tmp_path / 'vault')
    with vault.db() as db:
        db.executemany(
            "INSERT INTO assets(id,kind,title,captured_at,note_text,created_at) VALUES(?,?,?,?,?,'')",
            [(f'p{i:02}', 'photo', f'Lake {i}', '2021-04-01', '') for i in range(65)] + [
                ('older', 'photo', 'Lake 100%', '2011-03-06', ''),
                ('unknown', 'video', 'Lake', None, ''),
                ('text', 'note', 'Notebook', '2021-07-02', 'Lake' + '文' * 200),
            ])
        db.executemany("INSERT INTO people(id,created_at) VALUES(?,'')", [('a',), ('b',), ('c',)])
        db.executemany("""INSERT INTO faces(id,asset_id,person_id,ignored,box,embedding,thumb,confidence)
                          VALUES(?,?,?,?,'',X'00','',1)""", [
            ('1', 'older', 'a', 0), ('2', 'older', 'b', 0), ('3', 'older', 'b', 0),
            ('4', 'p64', 'a', 0), ('5', 'p64', 'b', 1), ('6', 'p64', 'c', 0),
        ])
    vault.save_story('Summer', 'Memories', asset_ids=['older', 'text'])
    yield vault
    vault.close()


def test_month_facets_and_stable_pages(library):
    page = library.timeline(include_months=True, order='oldest', query='lake')
    assert page['total'] == 68 and len(page['items']) == 60
    assert page['months'] == [{'month': '2011-03', 'count': 1}, {'month': '2021-04', 'count': 65},
                              {'month': '2021-07', 'count': 1}, {'month': 'unknown', 'count': 1}]
    rest = library.timeline(order='oldest', offset=60, query='lake')
    ids = [a['id'] for a in page['items'] + rest['items']]
    assert len(set(ids)) == 68 and ids[0] == 'older' and ids[-1] == 'unknown'
    page = library.timeline(month='2011-03', include_months=True, kind='photo')
    assert page['total'] == 1 and page['items'][0]['id'] == 'older'
    assert page['months'] == [{'month': '2021-04', 'count': 65}, {'month': '2011-03', 'count': 1}]
    assert library.timeline(month='unknown', kind='video', include_months=True)['total'] == 1
    assert library.timeline(month='2011-03', year='2021')['total'] == 0
    assert library.timeline(year='2021', month='2021-01', include_months=True)['total'] == 0


def test_story_filters_and_bounded_references(library):
    assert library.timeline(stories='linked', query='Summer')['total'] == 2
    assert library.timeline(stories='linked', query='%')['total'] == 1
    assert library.timeline(stories='unlinked', kind='photo')['total'] == 65
    assert len(library.timeline(kind='note', include_excerpt=True)['items'][0]['excerpt']) == 160
    assert library.timeline(asset_ids=[])['total'] == 0
    items = library.timeline(asset_ids=['text', 'p63', 'text', 'missing'])['items']
    assert [i['id'] for i in items] == ['text', 'p63']
    assert all(not i['excerpt'] and 'note_text' not in i and 'locations' not in i for i in items)


@pytest.mark.parametrize('bad', [{'kind': 'audio'}, {'stories': 'maybe'}, {'month': '2010-13'},
                                 {'month': "2021'--"}, {'asset_ids': 'p40'}, {'asset_ids': ['p40'] * 121}])
def test_invalid_filters(library, bad):
    with pytest.raises(ValueError):
        library.timeline(**bad)


def test_graph_evidence_drills_down_to_exact_distinct_assets(library):
    graph = library.graph(focus_id='b')
    assert graph['edges'] == [dict(a='a', b='b', count=1, first_seen='2011-03-06', last_seen='2011-03-06')]
    assert not graph['relationships']
    assert not library.graph(focus_id='b', year='2021')['edges']
    assert library.timeline(person_id='a', with_person_id='b', year='2021')['total'] == 0
    for edge in library.graph(focus_id='a')['edges']:
        page = library.timeline(person_id=edge['b'], with_person_id=edge['a'])
        assert page['total'] == edge['count'] == 1
        assert page['items'][0]['captured_at'] == edge['first_seen']


def test_graph_focus_includes_pairs_outside_overview(library):
    with library.db() as db:
        for i in range(26):
            db.execute("INSERT INTO people(id,created_at) VALUES(?,'')", (f'z{i}',))
            db.execute("""INSERT INTO faces(id,asset_id,person_id,box,embedding,thumb,confidence)
                          VALUES(?,'p10',?,'',X'00','',1)""", (f'z{i}', f'z{i}'))
    assert len(library.graph()['edges']) == 300
    assert len(library.graph(focus_id='z9')['edges']) == 25


def test_manual_labels_are_independent_and_concurrent_edits_are_checked(library):
    before = library.graph()['edges']
    old = library.add_relationship('b', 'c', '同学')
    assert not library.graph(focus_id='a')['relationships']
    with pytest.raises(ValueError):
        library.revise_relationship(old, '朋友', '2020-01-01', '2010-01-01')
    library.revise_relationship(old, '朋友', '2015-02-03')
    assert not library.graph(year='2011')['relationships']
    with pytest.raises(ValueError, match='变更'):
        library.remove_relationship(old)
    new, = library.graph(focus_id='b')['relationships']
    assert new['label'] == '朋友'
    library.remove_relationship(new)
    assert library.graph()['relationships'] == [] and library.graph()['edges'] == before


def test_old_tab_cannot_read_another_vault_or_change_labels(tmp_path):
    service = Service()
    try:
        service.call('vault.open', {'path': str(tmp_path)})
        token = service.vault_session
        assert service.call('timeline', {'vault_session': token})['total'] == 0
        for method in ('timeline', 'image', 'asset.date', 'asset.path', 'relationship.add', 'relationship.revise',
                       'relationship.remove', 'person.rename', 'person.faces', 'person.merge', 'face.split',
                       'biometrics.erase', 'export', 'source.add', 'scan.start', 'faces.start', 'job.cancel',
                       'baidu.status', 'baidu.scan_photos'):
            with pytest.raises(ValueError, match='资料库已切换'):
                service.call(method, {'vault_session': 'old'})
        with pytest.raises(ValueError, match='资料库已切换'):
            service.call('relationship.remove', {})
    finally:
        service.close()


def test_local_zoom_is_bounded_oriented_and_never_serves_replaced_bytes(library, tmp_path, monkeypatch):
    folder = tmp_path / 'originals'
    folder.mkdir()
    path = folder / '20241022_test.jpg'
    exif = Image.Exif()
    exif[270], exif[274] = 'private metadata', 6
    Image.new('RGB', (3200, 1600), (132, 45, 64)).save(path, exif=exif)
    asset = hash_file(path)
    sid = library.add_source(str(folder))['id']
    library.scan(sid, lambda *args: None, lambda: False)
    thumb = library.image(asset)['data']
    def zoom():
        return library.image(asset, variant='zoom')['data']
    raw = base64.b64decode(zoom().split(',')[1])
    with Image.open(BytesIO(raw)) as photo:
        assert photo.size == (1280, 2560) and not photo.getexif()
    assert b'private metadata' not in raw and hash_file(path) == asset
    assert library.image(asset)['data'] == thumb
    with monkeypatch.context() as patch:
        patch.setattr('yorevia.media.is_placeholder', lambda _: True)
        assert zoom() is None
    Image.new('RGB', (3200, 1600), 'blue').save(path)
    assert zoom() is None
    path.unlink()
    assert zoom() is None
    assert library.image(asset)['data'] == thumb
    assert library.image('text', variant='zoom')['data'] is None


def test_story_index_is_filtered_and_cover_is_opt_in(library):
    saved = library.save_story('new','body',asset_ids=['p01','older','text'],person_ids=['a','c'])
    with library.db() as db:
        db.execute("UPDATE assets SET thumb='foo.jpg' WHERE id='p01'")
    assert not any('cover_id' in story for story in library.stories())
    assert len(library.stories(with_cover=True)) == 2
    story, = library.stories(story_id=saved['id'],with_cover=True)
    assert story['cover_id']=='p01'
    assert story['asset_ids']==['text','p01','older']
    assert story['person_ids']==['a','c']
    assert library.stories(story_id='missing')==[]


def test_auto_focus_matches_year_and_avoids_unrelated_edges(library):
    graph = library.graph(auto_focus=True, focus_id='c', year='2011')
    assert graph['nodes'][0]['id'] == 'a'
    assert {p['id'] for p in graph['nodes']} == {'a','b'}
    assert [p['count'] for p in graph['nodes']] == [1,1]
    assert len(graph['edges']) == 1
    assert graph['edges'][0]['count'] == 1
    assert library.graph(auto_focus=True,year='2000')['nodes']==[]
    assert library.people()[0]['count']==2
    assert library.people(year='2021',person_id='a')[0]['count']==1
    library.erase_biometrics()
    assert all(not person['count'] for person in library.people())
    assert library.people(year='2011')==[]


def test_graph_keeps_dated_relationships_without_inventing_sightings(library):
    link = library.add_relationship('a', 'c', '队友', '2011-09-01', '2014-05-31')
    library.add_relationship('a', 'b', '无日期')
    graph = library.graph(year='2011', auto_focus=True, focus_id='c')
    assert graph['relationships'] == [link]
    assert not graph['edges']
    person = next(p for p in graph['nodes'] if p['id'] == 'c')
    assert not person['count'] and not person['first_seen'] and not person['last_seen']
    assert {p['id'] for p in library.people(year='2011')} == {'a', 'b'}
    assert library.timeline(person_id='a', with_person_id='c', year='2011')['total'] == 0
    for year in ('2012', '2014'):
        graph = library.graph(year=year, auto_focus=True, focus_id='a')
        assert graph['relationships'] == [link]
        assert {p['id'] for p in graph['nodes']} == {'a', 'c'}
        assert all(not p['count'] for p in graph['nodes'])
        assert not graph['edges']
    assert not library.graph(year='2015')['nodes']
    library.erase_biometrics()
    assert not library.people(year='2011')
    assert library.graph(year='2011', focus_id='a')['relationships'] == [link]
