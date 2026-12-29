"""Generated groups only. Exercise corrections, recovery and stale tabs together."""
from pathlib import Path

from PIL import Image
import pytest

from yorevia import backup
from yorevia.service import Service
from yorevia.vault import Vault


@pytest.fixture
def gallery(tmp_path):
    v = Vault(tmp_path/'Archive')
    with v.db() as db:
        db.executemany("INSERT INTO people VALUES(?,?,?,'2021')",
                       [('a','甲','哥哥'),('b','乙','妹妹'),('c','丙','同学')])
        db.executemany("""INSERT INTO assets(id,kind,title,captured_at,created_at)
                          VALUES(?,'photo',?,?,'')""",
                       [('old','旧照','2014-01-01'),('new','新照','2016-07-12'),('unknown','相片',None)])
        db.executemany("""INSERT INTO faces VALUES(?,?,?,'[]',X'00112233',?,0.99,?,?)""",
                       [('a1','old','a','a1.jpg',0,0),('a2','new','a','a2.jpg',1,0),
                        ('a3','unknown','a','a3.jpg',0,0),('b1','old','b','b1.jpg',0,0),
                        ('b2','new','b','b2.jpg',1,1),('c1','new','c','c1.jpg',0,0)])
    for i,face in enumerate(['a1','a2','a3','b1','b2','c1']):
        Image.new('RGB',(16,16),(100+i,178,90)).save(v.root/'faces'/f'{face}.jpg')
    yield v
    v.close()


def edit(v, action, ids, owner='a', **kwargs):
    return v.correct_faces(action=action, person_id=owner, face_ids=ids, **kwargs)


def groups(v):
    with v.db() as db:
        assert not db.execute('PRAGMA foreign_key_check').fetchall()
        return [tuple(r) for r in db.execute('SELECT id,person_id,locked,ignored FROM faces ORDER BY id')]


def refs(v):
    with v.db() as db:
        return {k:[tuple(r) for r in db.execute(f'SELECT * FROM {k} ORDER BY 1,2')]
                for k in ('people','relationships','draft_people','story_people')}


def test_filters_and_page_boundaries(gallery):
    v=gallery
    page=v.person_faces('a')
    assert page['counts']==dict(total=3,pending=2,confirmed=1,ignored=0)
    assert [f['id'] for f in page['items']]==['a2','a1','a3']
    assert v.person_faces('a',view='pending')['items'][0]['title']=='旧照'
    assert v.person_faces('b',view='ignored')['items'][0]['id']=='b2'
    assert v.person_faces('a',view='confirmed')['items'][0]['locked']==1
    with pytest.raises(ValueError):
        v.person_faces('a',view='invented')
    with v.db() as db:
        db.executemany("""INSERT INTO faces VALUES(?,'new','a','[]',X'00','',0.9,0,0)""",
                       [(f'z{i}',) for i in range(218)])
    first=v.person_faces('a',limit=1000)
    second=v.person_faces('a',offset=100)
    last=v.person_faces('a',offset=900)
    assert len(first['items'])==100 and len(second['items'])==100 and last['offset']==200
    assert len({f['id'] for f in first['items']+second['items']+last['items']})==221
    edit(v,'confirm',[f['id'] for f in second['items']])
    assert v.person_faces('a',view='confirmed')['total']==101


@pytest.mark.parametrize('action,ids,extra',[
    ('move',['a1','missing'],dict(target_id='b')),
    ('move',['a1','a2'],dict(target_id='a')),
    ('move',['a1','a2'],dict(target_id='gone')),
    ('move',['a1','a2'],dict(target_id='b',expected={'a1':0,'a2':0})),
    ('split',['a1','b1'],{}),('split',['a1'],dict(name='人'*101)),
    ('ignore',['a1','a1'],{}),('restore',['a1'],{}),
    ('confirm',['a2'],{}),('confirm',[],{}),('confirm',['a1']*101,{}),
    ('group',['a1'],{}),('ignore','a1',{})])
def test_invalid_or_stale_batch_does_not_partially_commit(gallery,action,ids,extra):
    before=groups(gallery)
    with pytest.raises(ValueError):
        edit(gallery,action,ids,**extra)
    assert before==groups(gallery) and not gallery.correction_history()
    assert len(gallery.people())==3


def test_confirm_move_split_and_undo_in_reverse(gallery):
    v=gallery
    before=groups(v)
    a=edit(v,'confirm',['a1','a3'],expected={'a1':0,'a3':0})
    assert v.person_faces('a',view='confirmed')['total']==3
    b=edit(v,'move',['a1','a2'],target_id='c')
    assert v.timeline(person_id='c')['total']==2  # two crops in the same asset count only once
    with pytest.raises(ValueError,match='安全撤销'):
        v.undo_correction(a['correction_id'])
    split=edit(v,'split',['a1','a2'],'c',name='  丁  ')
    assert v.person_faces(split['person_id'],view='confirmed')['total']==2
    assert next(p['name'] for p in v.people() if p['id']==split['person_id'])=='丁'
    for operation in (split,b,a):
        assert v.undo_correction(operation['correction_id'])['count']==2
    assert groups(v)==before and len(v.people())==3 and v.correction_history()==[]
    with pytest.raises(ValueError,match='过期'):
        v.undo_correction(a['correction_id'])


def test_hidden_faces_leave_search_graph_viewer_and_companions(gallery):
    v=gallery
    before=groups(v)
    hidden=edit(v,'ignore',['a1','a2'])
    assert not v.image(face_id='a1')['data']
    assert v.image(face_id='a1',variant='review')['data'].startswith('data:image/jpeg')
    assert v.timeline(year='2014',person_id='a')['total']==0
    assert not v.graph(focus_id='a')['edges']
    assert [p['id'] for p in v.timeline(year='2014',include_companions=True)['companions']]==['b']
    assert [f['id'] for f in v.detail('old')['faces']]==['b1']
    assert v.person_faces('a',view='ignored')['total']==2
    restore=edit(v,'restore',['a1','a2'])
    assert v.person_faces('a',view='confirmed')['total']==2
    v.undo_correction(restore['correction_id'])
    v.undo_correction(hidden['correction_id'])
    assert groups(v)==before


@pytest.mark.parametrize('change',['profile','relationship','story','draft','face'])
def test_undo_never_discards_edits_to_a_split_person(gallery,change):
    v=gallery
    split=edit(v,'split',['a1','a3'])
    new=split['person_id']
    if change=='profile':
        v.rename_person(new,'新名字','新备注')
    elif change=='relationship':
        v.add_relationship('a',new,'邻居')
    elif change=='story':
        v.save_story('标题','正文',person_ids=[new])
    elif change=='draft':
        v.save_draft('草稿','',person_ids=[new])
    else:
        edit(v,'move',['a2'],target_id=new)
    before=groups(v),refs(v)
    with pytest.raises(ValueError,match='安全撤销'):
        v.undo_correction(split['correction_id'])
    assert (groups(v),refs(v))==before


def linked(v):
    v.add_relationship('b','c','同学','2011-05-01','2013-01-01')
    v.add_relationship('a','b','家人')
    v.add_relationship('a','c','邻居')
    v.save_story('标题','私密故事内容',person_ids=['b','a'])
    story=v.stories()[0]
    draft=v.save_draft('标题','草稿内容',story_id=story['id'],base_updated_at=story['updated_at'],
                       person_ids=['b','c'])
    return story,draft['draft_id']


def test_merge_preview_direction_and_staleness(gallery):
    v=gallery
    story,draft=linked(v)
    preview=v.preview_merge('a','b')
    assert {k:n for k,n in preview.items() if k!='version'}==dict(
        faces=2,stories=1,relationships=2,mutual=1,drafts=1,shared=1)
    assert v.preview_merge('b','a')['version']!=preview['version']
    v.rename_person('b','刚刚修改')
    before=groups(v),refs(v)
    with pytest.raises(ValueError,match='已变化'):
        v.merge_people('a','b',preview['version'])
    assert (groups(v),refs(v))==before and not v.correction_history()


def test_merge_restore_membership_labels_links_and_editor_guards(gallery):
    v=gallery
    story,draft=linked(v)
    before=groups(v),refs(v)
    change=v.merge_people('a','b',v.preview_merge('a','b')['version'])
    updated=v.stories()[0]
    assert updated['person_ids']==['a'] and updated['updated_at']!=story['updated_at']
    current=v.get_draft(draft)
    assert current['revision']==2 and current['base_updated_at']==updated['updated_at']
    assert set(current['person_ids'])=={'a','c'}
    assert len(v.graph()['relationships'])==2
    assert v.person_faces('a')['counts']==dict(total=4,pending=2,confirmed=2,ignored=1)
    with v.db() as db:
        record=db.execute('SELECT payload FROM correction_history').fetchone()[0]
        assert all(omit not in record for omit in ('私密故事内容','草稿内容','a1.jpg','00112233'))
    assert all(k not in v.correction_history()[0] for k in ('payload','expected'))
    v.undo_correction(change['correction_id'])
    assert (groups(v),refs(v))==before
    assert v.get_draft(draft)['revision']==3
    assert v.get_draft(draft)['base_updated_at']==v.stories()[0]['updated_at']
    with pytest.raises(ValueError,match='其他窗口'):
        v.save_story('失效的旧窗口','内容',story_id=story['id'],base_updated_at=updated['updated_at'])
    with pytest.raises(ValueError,match='草稿'):
        v.discard_draft(draft,current['revision'])


def test_editing_merged_story_blocks_undo(gallery):
    v=gallery
    story,draft=linked(v)
    op=v.merge_people('a','b')
    v.save_story('后来编辑','保留',story_id=story['id'],person_ids=['a'])
    with pytest.raises(ValueError,match='安全撤销'):
        v.undo_correction(op['correction_id'])
    assert v.stories()[0]['title']=='后来编辑'
    assert len(v.correction_history())==1


def test_history_survives_backup_and_reopen_without_touching_source(gallery,tmp_path):
    v=gallery
    linked(v)
    before=groups(v),refs(v)
    op=v.merge_people('a','b')
    def idle(*_):
        return False
    record=backup.create(v,tmp_path,False,idle,idle)
    copy=backup.restore(record['path'],record['manifest_id'],tmp_path,v,idle,idle)
    restored=Vault(Path(copy['path']))
    try:
        assert restored.correction_history()==v.correction_history()
        restored.undo_correction(op['correction_id'])
        assert (groups(restored),refs(restored))==before
        assert len(v.people())==2
    finally:
        restored.close()


def test_history_limit_and_privacy_deletion(gallery):
    v=gallery
    for i in range(23):
        edit(v,'ignore' if i%2==0 else 'restore',['a1'])
    assert len(v.correction_history())==20
    v.erase_biometrics()
    assert v.correction_history()==[] and not list((v.root/'faces').glob('*.jpg'))
    assert len(v.people())==3


def test_wrong_vault_or_running_analysis_cannot_apply_corrections(tmp_path):
    app=Service()
    try:
        app.call('vault.open',dict(path=str(tmp_path)))
        scope=dict(vault_session=app.call('status')['vault_session'])
        for method in ('face.correct','corrections.list','corrections.undo','person.merge.preview'):
            for arguments in ({},{'vault_session':'old'}):
                with pytest.raises(ValueError,match='资料库已切换'):
                    app.call(method,arguments)
        assert app.call('corrections.list',scope)==[]
        app.active='analysis'
        app.jobs[app.active]={'status':'running'}
        for method in ('face.correct','corrections.undo','person.merge','face.split'):
            with pytest.raises(ValueError,match='整理任务'):
                app.call(method,scope)
        app.active=None
    finally:
        app.close()
