"""Only synthetic text and temporary vaults. Never use a personal profile."""
import sqlite3
import zipfile

import pytest

from yorevia.service import Service
from yorevia.vault import Vault


@pytest.fixture
def service(tmp_path):
    app = Service()
    app.call('vault.open', {'path': str(tmp_path)})
    try:
        yield app
    finally:
        app.close()


def session(app):
    return {'vault_session': app.call('status')['vault_session']}


def test_partial_draft_reopens_in_its_own_vault_only(service, tmp_path):
    original = session(service)
    content = dict(title='', body='\n未写完的 <故事> 🌊\n', happened_at='2018-06-01',
                   asset_ids=[], person_ids=[])
    first = service.call('draft.save', {**original, **content})
    assert first['revision'] == 1
    second = service.call('draft.save', {**original, **content, 'title': '  回家  ', **first})
    assert second == {**first, 'revision': 2}
    assert service.call('stories') == []
    assert service.call('summary')['stories'] == 0
    index = service.call('draft.list', original)
    assert len(index) == 1 and index[0]['title'] == '  回家  ' and 'body' not in index[0]
    with zipfile.ZipFile(service.call('export')['path']) as archive:
        for name in archive.namelist():
            assert '未写完'.encode() not in archive.read(name)
            assert '回家'.encode() not in archive.read(name)
    other = tmp_path / 'other'
    other.mkdir()
    service.call('vault.open', {'path': str(other)})
    assert service.call('draft.list', session(service)) == []
    for method in ('draft.list', 'draft.get', 'draft.save', 'draft.discard', 'story.save'):
        with pytest.raises(ValueError, match='资料库已切换'):
            service.call(method, {**original, **content, **second, 'title': 'old tab'})
    with pytest.raises(ValueError, match='资料库已切换'):
        service.call('draft.list')
    assert service.call('stories') == []
    service.call('vault.open', {'path': str(tmp_path)})
    assert session(service) != original
    restored = service.call('draft.get', {**session(service), 'draft_id': first['draft_id']})
    assert restored['title'] == '  回家  '
    for key in ('body', 'asset_ids', 'person_ids', 'happened_at'):
        assert restored[key] == content[key]


def test_save_and_clear_are_one_transaction(service):
    scope = session(service)
    data = dict(title='Story', body='text', person_ids=[], asset_ids=[])
    draft = service.call('draft.save', {**scope, **data})
    with pytest.raises(sqlite3.IntegrityError):
        service.call('story.save', {**scope, **data, **draft, 'asset_ids':['missing']})
    assert len(service.call('draft.list', scope)) == 1
    assert service.call('stories') == []
    with pytest.raises(ValueError):
        service.call('story.save', {**scope, **data, **draft, 'title':' '})
    assert len(service.call('draft.list', scope)) == 1
    service.call('story.save', {**scope, **data, **draft})
    assert service.call('draft.list', scope) == []
    assert len(service.call('stories')) == 1
    with pytest.raises(ValueError, match='草稿'):
        service.call('story.save', {**scope, **data, **draft})
    assert len(service.call('stories')) == 1


def test_old_tab_cannot_save_discard_or_revive_a_newer_draft(service):
    scope = session(service)
    content = dict(title='new', body='first')
    first = service.call('draft.save', {**scope, **content})
    second = service.call('draft.save', {**scope, **content, **first, 'body':'second'})
    for method in ('draft.discard', 'draft.save', 'story.save'):
        params = {} if method == 'draft.discard' else content
        with pytest.raises(ValueError, match='草稿'):
            service.call(method, {**scope, **first, **params})
    assert service.call('stories') == []
    assert service.call('draft.get', {**scope, 'draft_id': first['draft_id']})['body'] == 'second'
    service.call('draft.discard', {**scope, **second})
    with pytest.raises(ValueError, match='草稿'):
        service.call('draft.save', {**scope, **content, **second})
    assert service.call('draft.list', scope) == []


def test_edit_conflict_can_be_saved_as_a_copy(service):
    scope = session(service)
    story_id = service.call('story.save', {'title':'Old', 'body':'Original'})['id']
    stamp = service.call('stories')[0]['updated_at']
    edit = dict(title='Old', body='Local edits', story_id=story_id, base_updated_at=stamp)
    draft = service.call('draft.save', {**scope, **edit})
    service.call('story.save', {'title':'Other tab', 'body':'Newer', 'story_id':story_id})
    with pytest.raises(ValueError, match='故事已'):
        service.call('story.save', {**scope, **edit, **draft})
    assert len(service.call('draft.list', scope)) == 1
    service.call('story.save', {**scope, **edit, **draft, 'as_copy': True})
    assert sorted(s['body'] for s in service.call('stories')) == ['Local edits', 'Newer']
    assert service.call('draft.list', scope) == []


def test_migrate_previous_vault_and_update_draft_references(tmp_path):
    root = tmp_path / 'existing'
    old = Vault(root)
    story = old.save_story('An earlier story', 'Preserve this')
    with old.db() as db:
        db.execute('DROP TABLE IF EXISTS story_drafts')
    old.close()
    app = Service()
    try:
        app.call('vault.open', {'path': str(root)})
        scope = session(app)
        assert app.call('stories')[0]['id'] == story['id']
        assert app.call('draft.list', scope) == []
        with app.vault.db() as db:
            for person in ('p1','p2'):
                db.execute("INSERT INTO people VALUES(?,?,'','2024')", (person,person))
            db.execute("INSERT INTO assets(id,kind,title,created_at) VALUES('a','note','test','2024')")
        draft = app.call('draft.save', {**scope, 'title':'test', 'body':'', 'asset_ids':['a'], 'person_ids':['p2']})
        app.call('person.merge', {'keep':'p1', 'merge':'p2'})
        restored = app.call('draft.get', {**scope, 'draft_id':draft['draft_id']})
        assert restored['person_ids'] == ['p1'] and restored['asset_ids'] == ['a']
        assert restored['revision'] > draft['revision']
    finally:
        app.close()


@pytest.mark.parametrize('bad', [
    {'title':'x'*201}, {'body':'x'*200001}, {'asset_ids':'text'}, {'person_ids':[None]},
    {'happened_at':'2024-13-01'}, {'title':None}, {'revision':2},
])
def test_invalid_draft_does_not_write(service, bad):
    scope = session(service)
    with pytest.raises(ValueError):
        service.call('draft.save', {**scope, 'title':'', 'body':'', **bad})
    assert service.call('draft.list', scope) == []
