"""Only generated files in disposable directories, including every restore destination."""
from contextlib import closing
from pathlib import Path
import time

from PIL import Image
import pytest

from yorevia import backup
from yorevia.media import hash_file
from yorevia.service import Service
from yorevia.vault import Vault


def noop(*_):
    return False


@pytest.fixture
def source(tmp_path):
    original=tmp_path/'原件 和 日记'
    photos=original/'旅行'
    photos.mkdir(parents=True)
    image=photos/'20020202_山.jpg'
    Image.new('RGB',(1600,1050),(44,100,66)).save(image)
    (original/'note.md').write_text('纸上的字',encoding='utf8')
    vault=Vault(tmp_path/'Vault')
    src=vault.add_source(str(original))['id']
    vault.scan(src,noop,noop)
    asset=hash_file(image)
    with vault.db() as db:
        db.executemany("INSERT INTO people(id,name,created_at) VALUES(?,?,'')",[('a','甲'), ('b','乙')])
        db.execute("INSERT INTO faces(id,asset_id,person_id,box,embedding,thumb,confidence) VALUES('f',?,'a','[]',X'00','f.jpg',1)",(asset,))
    Image.new('RGB',(24,24),'green').save(vault.root/'faces/f.jpg')
    vault.add_relationship('a','b','同学')
    vault.save_story('旅途','旧日记',asset_ids=[asset],person_ids=['b'])
    vault.save_draft('未完','再写一段',asset_ids=[asset],person_ids=['a'])
    (vault.root/'exports/not-in-snapshot.zip').write_bytes(b'private export')
    (vault.root/'thumbs/orphan.jpg').write_bytes(b'unreferenced')
    yield vault,original,image,src,asset
    vault.close()


def create(vault,tmp_path,include=True):
    return backup.create(vault,tmp_path,include,noop,noop)


def recover(record,tmp_path,vault=None):
    result=backup.restore(record['path'],record['manifest_id'],tmp_path,vault,noop,noop)
    return Vault(Path(result['path']))


@pytest.mark.parametrize('include',[False,True])
def test_round_trip_offline_and_repeated_restore(source,tmp_path,include):
    v,original,image,sid,asset=source
    record=create(v,tmp_path,include)
    folder=Path(record['path'])
    assert record['counts']==dict(assets=2,people=2,stories=1,drafts=1,relationships=1,remote=0,
                                  previews=2,faces=1,originals=2,original_bytes=image.stat().st_size+(original/"note.md").stat().st_size,offline=0)
    assert record['files']==(6 if include else 4)
    assert not any((folder/name).exists() for name in ('exports','vault.sqlite','.lock','thumbs/orphan.jpg'))
    assert (folder/'originals').exists() is include
    renamed=original.rename(tmp_path/'已移动的原件')
    v.save_story('新增','晚于快照')
    verified=backup.verify(folder,noop,noop)
    assert verified['manifest_id']==record['manifest_id']
    with closing(recover(verified,tmp_path,v)) as restored, closing(recover(verified,tmp_path)) as again:
        assert len({v.root,restored.root,again.root})==3
        assert restored.summary()['stories']==again.summary()['stories']==1
        assert v.summary()['stories']==2
        assert restored.stories()[0]['asset_ids']==[asset]
        assert restored.stories()[0]['person_ids']==['b']
        draft=restored.get_draft(restored.list_drafts()[0]['draft_id'])
        assert draft['body']=='再写一段' and draft['person_ids']==['a'] and draft['asset_ids']==[asset]
        assert restored.graph()['relationships'][0]['label']=='同学'
        assert restored.image(face_id='f')['data'] and restored.image(asset_id=asset)['data']
        assert not list((restored.root/'exports').iterdir())
        if include:
            copy=restored.asset_path(asset)
            assert copy.is_relative_to(restored.root.parent/'Originals')
            assert hash_file(copy)==asset and copy.name==image.name
            assert restored.image(asset_id=asset,variant='zoom')['data']
            assert restored.scan(sid,noop,noop)['added']==0
        else:
            assert restored.summary()['sources'][0]['detached']
            with pytest.raises(ValueError):
                restored.asset_path(asset)
            with pytest.raises(ValueError,match='重新连接'):
                restored.scan(sid,noop,noop)
            restored.relink_source(sid,str(renamed))
            assert not restored.timeline()['items'][0]['available']
            assert restored.scan(sid,noop,noop)['duplicates']==2
            assert restored.asset_path(asset).is_relative_to(renamed)
            assert not restored.summary()['sources'][0]['detached']
    assert backup.verify(folder,noop,noop)==verified


def test_snapshot_can_be_taken_during_story_edits(source,tmp_path):
    v,*_=source
    changed=[]
    def progress(done,_total,_phase):
        if done==1 and not changed:
            changed.append(v.save_story('另一个标签页','快照之后'))
    record=backup.create(v,tmp_path,False,progress,noop)
    assert changed and record['counts']['stories']==1
    assert len(v.stories())==2
    with closing(recover(record,tmp_path)) as other:
        assert len(other.stories())==1


@pytest.mark.parametrize('target',['library.sqlite','identity.json','checksums.jsonl','faces/f.jpg','manifest.json','original'])
def test_damage_never_publishes_partial_vault(source,tmp_path,target):
    v,*_=source
    record=create(v,tmp_path)
    folder=Path(record['path'])
    path=next((folder/'originals').rglob('*.jpg')) if target=='original' else folder/target
    path.write_bytes(path.read_bytes()[:10]+b'incomplete')
    with pytest.raises(ValueError):
        backup.verify(folder,noop,noop)
    with pytest.raises(ValueError):
        recover(record,tmp_path,v)
    assert not list(tmp_path.glob('Yorevia-Restored-*'))
    assert not list(tmp_path.glob('.yorevia-part-*'))
    assert v.summary()['assets']==2


def test_verified_copy_checked_again_on_restore_and_no_following_links(source,tmp_path):
    v,*_=source
    record=create(v,tmp_path)
    root=Path(record['path'])
    marker=root/'manifest.json'
    original=marker.read_bytes()
    marker.write_bytes(original+b' ')
    with pytest.raises(ValueError,match='重新校验'):
        recover(record,tmp_path)
    marker.write_bytes(original)
    try:
        (root/'faces').rename(tmp_path/'other')
        (root/'faces').symlink_to(tmp_path/'other',target_is_directory=True)
    except OSError:
        pytest.skip('No symlink support')
    with pytest.raises(ValueError):
        backup.verify(root,noop,noop)
    with pytest.raises(ValueError):
        recover(record,tmp_path)
    assert not list(tmp_path.glob('Yorevia-Restored-*'))


def test_invalid_and_overlapping_destinations_and_different_original(source,tmp_path):
    v,folder,image,_,_=source
    with pytest.raises(ValueError):
        create(v,v.root)
    with pytest.raises(ValueError):
        create(v,folder)
    copy=create(v,tmp_path,False)
    with pytest.raises(ValueError):
        recover(copy,Path(copy['path']))
    image.write_bytes(b'new file')
    with pytest.raises(ValueError,match='原件'):
        create(v,tmp_path,True)
    assert len(list(tmp_path.glob('Yorevia-Backup-*')))==1
    assert not list(tmp_path.glob('.yorevia-part-*'))


def test_cancel_and_disk_full_leave_no_output(source,tmp_path,monkeypatch):
    v,*_=source
    recorded=[]
    stop=lambda:len(recorded)>2
    result=backup.create(v,tmp_path,True,lambda *args:recorded.append(args),stop)
    assert result['cancelled'] and not list(tmp_path.glob('Yorevia-Backup-*'))
    record=create(v,tmp_path)
    recorded.clear()
    result=backup.restore(record['path'],record['manifest_id'],tmp_path,None,lambda *args:recorded.append(args),stop)
    assert result['cancelled'] and not list(tmp_path.glob('Yorevia-Restored-*'))
    def no_space(*_):
        raise OSError(28,'test disk full')
    monkeypatch.setattr(backup,'_copy_or_hash',no_space)
    with pytest.raises((OSError,ValueError)):
        create(v,tmp_path)
    assert not list(tmp_path.glob('.yorevia-part-*'))
    assert v.summary()['assets']==2


def test_failed_backup_cannot_be_used_as_a_grant(source,tmp_path):
    v,*_=source
    with closing(Service()) as svc:
        assert svc.call('status')['vault'] is None
        with pytest.raises(ValueError):
            svc.call('backup.restore',{'verification_id':'missing','destination':str(tmp_path)})
        with pytest.raises(ValueError):
            svc.call('backup.open',{'restore_id':'missing','path':str(v.root)})
        info=create(v,tmp_path)
        with pytest.raises(ValueError,match='恢复备份'):
            svc.call('vault.open',{'path':info['path']})
        assert not (Path(info['path'])/'YoreviaVault').exists()
        checked=svc.call('backup.verify',{'path':info['path']})
        def complete(job):
            limit=time.monotonic()+10
            while time.monotonic()<limit:
                state=svc.call('job.status',job)
                if state['status']!='running':
                    assert state['status']=='done',state
                    return state['result']
                time.sleep(.01)
            pytest.fail('Timed out')
        complete(checked)
        job=svc.call('backup.restore',{'verification_id':checked['job_id'],'destination':str(tmp_path)})
        saved=complete(job)
        assert svc.call('status')['vault'] is None
        opened=svc.call('backup.open',{'restore_id':job['job_id']})
        assert opened['path']==saved['path']
        with pytest.raises(ValueError,match='切换'):
            svc.call('backup.start',{'destination':str(tmp_path)})
        assert svc.call('backup.info',{'vault_session':svc.vault_session})['drafts']==1


def test_restore_early_web_snapshot_without_optional_indexes_or_journal(source,tmp_path):
    v,_,_,_,asset=source
    with v.db() as db:
        db.execute('DROP INDEX ix_assets_period')
        db.execute('DROP INDEX ix_faces_companions')
        db.execute('DROP TABLE correction_history')
    old=create(v,tmp_path,False)
    with closing(recover(old,tmp_path)) as restored:
        assert restored.correction_history()==[]
        assert restored.stories()[0]['asset_ids']==[asset]
        assert restored.timeline(include_companions=True)['companion_count']==1
        with restored.db() as db:
            indexes=[r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='index'")]
            assert {'ix_assets_period','ix_faces_companions'}.issubset(indexes)


@pytest.mark.parametrize('picked_parent',[False,True])
@pytest.mark.parametrize('damage',['no-marker','no-database','bad-marker','empty','truncated','foreign'])
def test_opening_incomplete_library_never_creates_an_empty_replacement(tmp_path,picked_parent,damage):
    import sqlite3
    parent=tmp_path/'faulty'
    root=parent/'YoreviaVault'
    with closing(Vault(root)) as v:
        v.save_story('保留原始数据','一段文字')
    marker=root/'vault.json'
    database=root/'vault.sqlite'
    if damage=='no-marker':
        marker.unlink()
    elif damage=='no-database':
        database.unlink()
    elif damage=='bad-marker':
        marker.write_bytes(b'{')
    elif damage=='foreign':
        database.unlink()
        with closing(sqlite3.connect(database)) as other:
            other.execute('CREATE TABLE unrelated(id INTEGER)')
    else:
        database.write_bytes(b'' if damage=='empty' else b'broken'*23)
    before={p.name:p.read_bytes() for p in (marker,database) if p.exists()}
    with closing(Service()) as service:
        active=service.call('vault.open',dict(path=str(tmp_path)))['path']
        session=service.vault_session
        with pytest.raises(ValueError,match='缺失、损坏'):
            service.call('vault.open',dict(path=str(parent if picked_parent else root)))
        assert service.vault_session==session and service.call('summary')['path']==active
    assert {p.name:p.read_bytes() for p in (marker,database) if p.exists()}==before
    assert not (root/'YoreviaVault').exists()


def test_lost_database_is_not_recreated_on_access_or_shutdown(tmp_path):
    root=tmp_path/'照片 #100% 2024'
    with closing(Vault(root)) as v:
        v.save_story('原库','旧内容')
        database=root/'vault.sqlite'
        database.rename(root/'saved.sqlite')
        with pytest.raises(ValueError,match='缺失、损坏'):
            v.summary()
        assert not database.exists()
    assert not database.exists()
    (root/'saved.sqlite').rename(database)
    with closing(Vault(root)) as recovered:
        assert recovered.stories()[0]['body']=='旧内容'
